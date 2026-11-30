import os

os.environ.setdefault("LENSAX_LLM_MODE", "mock")
os.environ.setdefault("LENSAX_NOTIFIER_INTERVAL", "3600")

from fastapi.testclient import TestClient  # noqa: E402

from hub.main import app, notifier, ws  # noqa: E402
from hub.rag import tokenize  # noqa: E402

client = TestClient(app)


def test_tokenize_korean_bigrams():
    toks = tokenize("결제 승인 API")
    assert "결제" in toks and "승인" in toks and "api" in toks


def test_rag_finds_timeout_doc_with_scope():
    hits = ws.docs.search("승인 API 타임아웃 몇 초", scopes=["common", "dev"])
    assert hits and hits[0].chunk.doc.startswith("dev/")
    assert not ws.docs.search("승인 API 타임아웃", scopes=["sales"]) or \
        all(h.chunk.scope == "sales" for h in ws.docs.search("승인 API 타임아웃", scopes=["sales"]))


def test_profiles_inherit():
    dev = ws.profiles["dev"]
    assert "렌삭스" in dev.system_prompt and "개발자" in dev.system_prompt
    assert dev.doc_scopes == ["common", "dev"]


def test_briefing_for_dev():
    b = client.get("/api/briefing/kim").json()
    assert b["user"]["department"] == "개발팀"
    titles = [m["title"] for m in b["meetings"]]
    assert "결제 모듈 장애 회고" in titles
    assert all(t["id"].startswith("jira:PAY") for t in b["tasks"])  # 영업 티켓은 안 보임
    assert b["focus"] and b["spoken"]


def test_ask_returns_sources():
    r = client.post("/api/ask", json={"user_id": "kim", "question": "승인 API 타임아웃이 몇 초야?"}).json()
    assert r["sources"] and "5초" in r["sources"][0]["text"]


def test_sales_cannot_see_dev_docs():
    r = client.post("/api/ask", json={"user_id": "lee", "question": "승인 API 타임아웃"}).json()
    assert all(not s["doc"].startswith("dev/") for s in r["sources"])


def test_reply_draft_uses_pricing_policy():
    r = client.post("/api/reply-draft", json={"user_id": "lee", "item_id": "mail:e3"}).json()
    assert any(s["doc"] == "sales/가격정책" for s in r["sources"])
    assert r["draft"]


def test_meeting_flow_generates_minutes():
    sid = client.post("/api/meetings", json={"user_id": "kim", "title": "장애 회고"}).json()["id"]
    r = client.post(f"/api/meetings/{sid}/segments", json={"speaker": "박리드", "text": "승인 API 타임아웃 5초 설정이 문제였죠"}).json()
    assert r["hints"], "관련 문서가 회의 중 참고 정보로 떠야 함"
    client.post(f"/api/meetings/{sid}/segments", json={"speaker": "박리드", "text": "재시도는 최대 3회로 하기로 결정합시다"})
    client.post(f"/api/meetings/{sid}/segments", json={"speaker": "박리드", "text": "김개발님이 금요일까지 PAY-231 처리해 주세요"})
    m = client.post(f"/api/meetings/{sid}/end").json()["minutes"]
    assert "결정 사항" in m and "재시도는 최대 3회" in m and "금요일까지" in m


def test_meeting_reminder_and_new_item_events():
    from datetime import datetime, timedelta
    notifier.seen["park"] = {i.id for i in ws.items("park")}
    evs = notifier.pending_events("park", now=datetime.now() + timedelta(minutes=5))
    assert any(e["type"] == "meeting_reminder" for e in evs)
    client.post("/api/demo/inject", json={"to": ["park"], "title": "테스트 메일", "sender": "x"})
    evs = notifier.pending_events("park")
    assert any(e["type"] == "new_item" and "테스트 메일" in e["title"] for e in evs)


def test_websocket_rejects_unknown_user():
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/nobody") as s:
            s.receive_json()


def test_static_simulator_served():
    assert "LENSAX" in client.get("/").text


def test_look_accepts_photo_and_question():
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 2048
    r = client.post("/api/look", data={"user_id": "kim", "question": "이 문서의 승인 API 타임아웃 설정 맞아?"},
                    files={"image": ("p.jpg", jpeg, "image/jpeg")})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] and body["sources"]


def test_look_default_question():
    r = client.post("/api/look", data={"user_id": "kim"}, files={"image": ("p.jpg", b"\xff\xd8xx", "image/jpeg")})
    assert r.json()["question"].startswith("지금 내가 보고 있는 것")


def test_glass_ask_routes_visual_question_to_photo():
    r = client.post("/api/glass/ask", data={"user_id": "kim", "question": "이 문서에 적힌 내용 맞아?"},
                    files={"image": ("g.jpg", b"\xff\xd8xx", "image/jpeg")}).json()
    assert r["route"] == "look" and r["answer"]


def test_glass_ask_routes_plain_question_to_docs_even_with_photo():
    r = client.post("/api/glass/ask", data={"user_id": "kim", "question": "결제 승인 타임아웃 몇 초야?"},
                    files={"image": ("g.jpg", b"\xff\xd8xx", "image/jpeg")}).json()
    assert r["route"] == "ask" and "5초" in r["sources"][0]["text"]


def test_glass_ask_photo_only_and_empty():
    r = client.post("/api/glass/ask", data={"user_id": "kim"}, files={"image": ("g.jpg", b"\xff\xd8xx", "image/jpeg")}).json()
    assert r["route"] == "look"
    assert client.post("/api/glass/ask", data={"user_id": "kim"}).status_code == 400
