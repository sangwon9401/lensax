"""브릿지 ↔ 허브 통합 테스트. 허브를 ASGI로 직접 붙여 네트워크 없이 전체 흐름을 확인한다."""
import os
import time

os.environ.setdefault("LENSAX_LLM_MODE", "mock")
os.environ.setdefault("LENSAX_NOTIFIER_INTERVAL", "3600")

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import hub.main as hub_main  # noqa: E402
from bridge.app import create_app, is_visual  # noqa: E402
from bridge.speaker import Speaker  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 1024
WAV = b"RIFF" + b"\0" * 40 + b"\0" * 3200


@pytest.fixture()
def bridge(monkeypatch):
    heard = {"text": "결제 승인 타임아웃 몇 초야?"}
    monkeypatch.setattr(hub_main.stt, "available", lambda: True)
    monkeypatch.setattr(hub_main.stt, "transcribe", lambda audio, model, suffix=".wav": heard["text"])
    speaker = Speaker(enabled=False)
    app = create_app("http://hub", "kim", speaker, transport=httpx.ASGITransport(app=hub_main.app),
                     listen_notifications=False)
    with TestClient(app) as c:
        yield c, speaker, heard


def wait_for(speaker, n, timeout=5.0):
    t0 = time.time()
    while len(speaker.spoken) < n and time.time() - t0 < timeout:
        time.sleep(0.02)
    assert len(speaker.spoken) >= n, speaker.spoken
    return speaker.spoken


def test_visual_word_detection():
    assert is_visual("이거 뭐라고 써 있어?")
    assert not is_visual("오늘 회의 몇 시야?")


def test_first_hello_triggers_briefing(bridge):
    c, sp, _ = bridge
    assert c.get("/glass/hello?device=g1&rssi=-40&uptime=3").status_code == 200
    spoken = wait_for(sp, 1)
    assert "김개발님" in spoken[0]
    c.get("/glass/hello?device=g1")  # 두 번째 신호는 브리핑 반복 안 함
    time.sleep(0.2)
    assert len(sp.spoken) == 1


def test_tap_photo_is_described(bridge):
    c, sp, _ = bridge
    assert c.post("/glass/photo?device=g1&sid=1&mode=describe", content=JPEG).status_code == 200
    assert "사진" in wait_for(sp, 1)[0]


def test_voice_question_goes_to_docs(bridge):
    c, sp, _ = bridge
    c.post("/glass/photo?device=g1&sid=2&mode=attach", content=JPEG)
    c.post("/glass/voice?device=g1&sid=2", content=WAV)
    ans = wait_for(sp, 1)[0]
    assert "5초" in ans  # 사내 문서(결제시스템 운영가이드)에서 찾은 답
    kinds = [e["kind"] for e in c.app.state.bridge.log]
    assert "heard" in kinds and "answer" in kinds


def test_visual_voice_question_uses_photo(bridge):
    c, sp, heard = bridge
    heard["text"] = "이 문서에 적힌 타임아웃 맞아?"
    c.post("/glass/photo?device=g1&sid=3&mode=attach", content=JPEG)
    c.post("/glass/voice?device=g1&sid=3", content=WAV)
    assert "사진" in wait_for(sp, 1)[0]  # mock 비전 응답


def test_status_page(bridge):
    c, _, _ = bridge
    c.get("/glass/hello?device=g1")
    assert "LENSAX Bridge" in c.get("/").text
