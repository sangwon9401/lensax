"""LENSAX Hub API 서버.

실행: uvicorn hub.main:app --host 0.0.0.0 --port 8000
글래스 시뮬레이터: http://localhost:8000/
"""
from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import assistant, stt
from .config import ROOT, settings
from .meeting import MeetingManager
from .models import Item
from .notifier import Notifier
from .workspace import Workspace

ws = Workspace(settings)
meetings = MeetingManager(ws)
notifier = Notifier(ws)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(notifier.run())
    yield
    task.cancel()


app = FastAPI(title="LENSAX Hub", lifespan=lifespan)


def _user(user_id: str):
    try:
        return ws.user(user_id)
    except KeyError:
        raise HTTPException(404, f"알 수 없는 사용자: {user_id}")


class AskReq(BaseModel):
    user_id: str
    question: str
    meeting_id: str | None = None


class ReplyReq(BaseModel):
    user_id: str
    item_id: str
    intent: str = ""


class MeetingStartReq(BaseModel):
    user_id: str
    title: str
    participants: list[str] | None = None


class SegmentReq(BaseModel):
    speaker: str
    text: str


class InjectReq(BaseModel):
    to: list[str]
    source: str = "mail"          # mail | messenger | jira
    title: str
    body: str = ""
    sender: str = ""
    needs_reply: bool = True


@app.get("/api/health")
async def health():
    return {"ok": True, "llm": await ws.llm.health(), "stt": stt.available(), "docs": len(ws.docs.chunks)}


@app.get("/api/users")
def users():
    return [{"id": u.id, "name": u.name, "department": ws.profile_for(u).name} for u in ws.users.values()]


@app.get("/api/briefing/{user_id}")
async def briefing(user_id: str):
    _user(user_id)
    return await assistant.morning_briefing(ws, user_id)


@app.get("/api/items/{user_id}")
def items(user_id: str, kind: str | None = None):
    _user(user_id)
    return [i.to_dict() for i in ws.items(user_id, kind)]


@app.post("/api/ask")
async def ask(req: AskReq):
    _user(req.user_id)
    extra = ""
    if req.meeting_id and req.meeting_id in meetings.sessions:
        s = meetings.get(req.meeting_id)
        extra = f"회의 '{s.title}' 진행 중. 최근 발화:\n{s.transcript(last=8)}"
    return await assistant.ask(ws, req.user_id, req.question, extra)


@app.post("/api/reply-draft")
async def reply_draft(req: ReplyReq):
    _user(req.user_id)
    try:
        return await assistant.draft_reply(ws, req.user_id, req.item_id, req.intent)
    except KeyError:
        raise HTTPException(404, "항목을 찾을 수 없습니다")


@app.post("/api/meetings")
def meeting_start(req: MeetingStartReq):
    _user(req.user_id)
    s = meetings.start(req.user_id, req.title, req.participants)
    return {"id": s.id, "title": s.title, "started": s.started.isoformat()}


@app.post("/api/meetings/{sid}/segments")
async def meeting_segment(sid: str, req: SegmentReq):
    if sid not in meetings.sessions:
        raise HTTPException(404, "회의 없음")
    hints = meetings.add_segment(sid, req.speaker, req.text)
    s = meetings.get(sid)
    for h in hints:
        for p in set(s.participants) | {s.owner}:
            await notifier.send(p, {"type": "meeting_hint", "title": f"참고: {h.chunk.heading}",
                                    "body": h.chunk.text[:200], "source": h.chunk.doc})
    return {"count": len(s.segments), "hints": [h.to_dict() for h in hints]}


@app.post("/api/meetings/{sid}/end")
async def meeting_end(sid: str):
    if sid not in meetings.sessions:
        raise HTTPException(404, "회의 없음")
    s = await meetings.end(sid)
    return {"id": s.id, "minutes": s.minutes}


@app.post("/api/stt")
async def speech_to_text(file: UploadFile = File(...)):
    if not stt.available():
        raise HTTPException(501, "STT 미설치: pip install faster-whisper 후 모델을 반입하세요")
    audio = await file.read()
    suffix = "." + (file.filename or "a.webm").rsplit(".", 1)[-1]
    text = await asyncio.to_thread(stt.transcribe, audio, settings.stt_model, suffix)
    return {"text": text}


@app.post("/api/look")
async def look(user_id: str = Form(...), question: str = Form(""), image: UploadFile = File(...)):
    """안경 카메라 사진(+질문) → 답변."""
    _user(user_id)
    data = await image.read()
    if not data:
        raise HTTPException(400, "빈 이미지")
    return await assistant.look(ws, user_id, data, question)


@app.post("/api/glass/ask")
async def glass_ask(user_id: str = Form(...), question: str = Form(""),
                    audio: UploadFile | None = File(None), image: UploadFile | None = File(None)):
    """안경(또는 웹캠 시뮬레이터)의 질문 하나를 처리한다.

    음성이 오면 STT로 바꾸고, 사진이 있고 '보고 있는 것'에 대한 질문이면 비전 모델로, 아니면 문서 Q&A로 보낸다.
    """
    _user(user_id)
    heard = question.strip()
    if audio is not None:
        if not stt.available():
            raise HTTPException(501, "STT 미설치: pip install faster-whisper 후 모델을 반입하세요")
        data = await audio.read()
        suffix = "." + (audio.filename or "a.webm").rsplit(".", 1)[-1]
        heard = (await asyncio.to_thread(stt.transcribe, data, settings.stt_model, suffix)).strip()
    img = await image.read() if image is not None else b""
    if img and (not heard or assistant.is_visual(heard)):
        route, r = "look", await assistant.look(ws, user_id, img, heard)
    elif heard:
        route, r = "ask", await assistant.ask(ws, user_id, heard)
    else:
        raise HTTPException(400, "질문이나 사진이 필요합니다")
    return {"heard": heard, "route": route, **r}


@app.post("/api/demo/inject")
async def demo_inject(req: InjectReq):
    """데모용: 새 메일/메시지가 도착한 상황을 만든다."""
    kind = {"mail": "mail", "messenger": "message", "jira": "task"}[req.source]
    conn = ws.connectors[req.source]
    item = Item(id=f"{req.source}:demo-{uuid.uuid4().hex[:6]}", source=req.source, kind=kind, title=req.title,
                body=req.body, at=datetime.now(), sender=req.sender, needs_reply=req.needs_reply, priority=2)
    conn.push(item, req.to)
    await notifier.tick()
    return item.to_dict()


@app.websocket("/ws/{user_id}")
async def websocket(sock: WebSocket, user_id: str):
    if user_id not in ws.users:
        await sock.close(code=4404)
        return
    await notifier.connect(user_id, sock)
    try:
        for ev in notifier.pending_events(user_id):
            await sock.send_json(ev)
        while True:
            await sock.receive_text()  # keepalive
    except WebSocketDisconnect:
        notifier.disconnect(user_id, sock)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
