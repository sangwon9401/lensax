"""브릿지 서버.

안경(ESP32-S3) ──Wi-Fi HTTP──▶ 브릿지(자리 PC) ──▶ 사내 허브
                                  │
                                  └─▶ PC에 연결된 이어폰으로 음성 출력

안경 → 브릿지 프로토콜 (펌웨어와 맞춰야 함):
  GET  /glass/hello?device=ID&rssi=..&uptime=..      30초마다 생존 신호 (첫 신호 = 착용 → 아침 브리핑)
  POST /glass/photo?device=ID&sid=N&mode=describe    짧게 누름: 사진 설명 (body: image/jpeg)
  POST /glass/photo?device=ID&sid=N&mode=attach      길게 누름: 다음 음성 질문에 첨부할 사진
  POST /glass/voice?device=ID&sid=N                  길게 누름: 음성 질문 (body: audio/wav)
안경의 HTTP 요청에는 바로 200으로 답하고, 실제 처리는 백그라운드에서 한다 (안경이 기다리지 않도록).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from .speaker import Speaker

log = logging.getLogger("lensax.bridge")

# 이런 말이 들어가면 '보고 있는 것'에 대한 질문으로 보고 사진과 함께 비전 모델에 보낸다
VISUAL_WORDS = ("이거", "이건", "이게", "저거", "저건", "여기", "이 문서", "이 화면", "보이는", "보여", "읽어",
                "화면", "사진", "봐", "뭐라고 써", "적혀")
WEAR_GAP_SEC = 10 * 60  # 이 시간 이상 신호가 없다가 다시 오면 '다시 착용'으로 본다
PHOTO_TTL_SEC = 60


@dataclass
class State:
    last_seen: dict[str, float] = field(default_factory=dict)
    device_info: dict[str, dict] = field(default_factory=dict)
    pending_photos: dict[str, tuple[float, bytes]] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)

    def record(self, kind: str, **kw) -> None:
        self.log.append({"t": time.strftime("%H:%M:%S"), "kind": kind, **kw})
        self.log[:] = self.log[-100:]


def is_visual(text: str) -> bool:
    return any(w in text for w in VISUAL_WORDS)


def create_app(hub_url: str, user_id: str, speaker: Speaker | None = None,
               transport: httpx.AsyncBaseTransport | None = None, listen_notifications: bool = True) -> FastAPI:
    speaker = speaker or Speaker()
    state = State()
    tasks: set[asyncio.Task] = set()

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=hub_url, timeout=120, transport=transport)

    def background(coro) -> None:
        t = asyncio.create_task(coro)
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    async def guarded(name: str, coro) -> None:
        try:
            await coro
        except Exception as e:
            log.exception("%s 실패", name)
            state.record("error", where=name, error=str(e))
            speaker.say("허브와 통신하지 못했어요.")

    async def briefing() -> None:
        async with client() as c:
            b = (await c.get(f"/api/briefing/{user_id}")).raise_for_status().json()
        state.record("briefing", text=b["spoken"])
        speaker.say(b["spoken"])

    async def describe(photo: bytes) -> None:
        async with client() as c:
            r = (await c.post("/api/look", data={"user_id": user_id},
                              files={"image": ("glass.jpg", photo, "image/jpeg")})).raise_for_status().json()
        state.record("look", answer=r["answer"])
        speaker.say(r["answer"])

    async def voice(wav: bytes, photo: bytes | None) -> None:
        async with client() as c:
            r = await c.post("/api/stt", files={"file": ("voice.wav", wav, "audio/wav")})
            if r.status_code == 501:
                speaker.say("음성 인식이 아직 설치되지 않았어요.")
                state.record("error", where="stt", error=r.json().get("detail"))
                return
            text = r.raise_for_status().json()["text"].strip()
            state.record("heard", text=text)
            if not text:
                speaker.say("잘 못 들었어요. 다시 말씀해 주세요.")
                return
            if photo and is_visual(text):
                r = await c.post("/api/look", data={"user_id": user_id, "question": text},
                                 files={"image": ("glass.jpg", photo, "image/jpeg")})
            else:
                r = await c.post("/api/ask", json={"user_id": user_id, "question": text})
            ans = r.raise_for_status().json()["answer"]
        state.record("answer", text=ans)
        speaker.say(ans)

    async def notifications() -> None:
        """허브의 실시간 알림(회의 리마인더, 새 메일 등)을 받아 읽어 준다."""
        import websockets

        ws_url = hub_url.replace("http", "ws", 1).rstrip("/") + f"/ws/{user_id}"
        while True:
            try:
                async with websockets.connect(ws_url) as sock:
                    log.info("허브 알림 연결됨: %s", ws_url)
                    async for raw in sock:
                        ev = json.loads(raw)
                        state.record("notify", title=ev.get("title"))
                        speaker.say(ev.get("title", ""))
            except Exception as e:
                log.warning("허브 알림 연결 끊김 (%s), 5초 후 재시도", e)
                await asyncio.sleep(5)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        t = asyncio.create_task(notifications()) if listen_notifications else None
        yield
        if t:
            t.cancel()

    app = FastAPI(title="LENSAX Bridge", lifespan=lifespan)
    app.state.bridge = state
    app.state.speaker = speaker

    @app.get("/glass/hello")
    async def hello(device: str, rssi: int | None = None, uptime: int | None = None):
        now = time.time()
        prev = state.last_seen.get(device)
        state.last_seen[device] = now
        state.device_info[device] = {"rssi": rssi, "uptime": uptime}
        if prev is None or now - prev > WEAR_GAP_SEC:
            state.record("wear", device=device)
            background(guarded("briefing", briefing()))
        return {"ok": True, "user": user_id}

    @app.post("/glass/photo")
    async def photo(request: Request, device: str, sid: str, mode: str = "describe"):
        body = await request.body()
        state.last_seen[device] = time.time()
        state.record("photo", device=device, sid=sid, mode=mode, bytes=len(body))
        if mode == "attach":
            now = time.time()
            for k, (ts, _) in list(state.pending_photos.items()):
                if now - ts > PHOTO_TTL_SEC:
                    del state.pending_photos[k]
            state.pending_photos[f"{device}:{sid}"] = (now, body)
        else:
            background(guarded("describe", describe(body)))
        return {"ok": True}

    @app.post("/glass/voice")
    async def voice_ep(request: Request, device: str, sid: str):
        body = await request.body()
        state.last_seen[device] = time.time()
        state.record("voice", device=device, sid=sid, bytes=len(body))
        ph = state.pending_photos.pop(f"{device}:{sid}", None)
        background(guarded("voice", voice(body, ph[1] if ph else None)))
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    async def status():
        rows = "".join(f"<tr><td>{e['t']}</td><td>{e['kind']}</td><td>{_esc(json.dumps({k: v for k, v in e.items() if k not in ('t', 'kind')}, ensure_ascii=False))}</td></tr>"
                       for e in reversed(state.log))
        devs = "".join(f"<li>{d}: {int(time.time() - ts)}초 전, {state.device_info.get(d)}</li>" for d, ts in state.last_seen.items())
        return f"""<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=3>
<title>LENSAX Bridge</title><body style="font-family:system-ui;background:#0b0f14;color:#dbe7f3;padding:16px">
<h2>LENSAX Bridge</h2><p>사용자: <b>{user_id}</b> · 허브: {hub_url}</p>
<h3>안경</h3><ul>{devs or '<li>아직 연결된 안경 없음</li>'}</ul>
<h3>최근 이벤트</h3><table cellpadding=4>{rows}</table></body>"""

    return app


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
