"""브리핑, 질의응답, 답장 초안 등 '비서' 기능.

SLM은 길고 복잡한 추론에 약하므로, 정렬·필터·우선순위 같은 구조적인 일은 코드가 하고
모델에게는 '짧게 말로 정리하기'만 맡기는 것이 기본 원칙이다.
"""
from __future__ import annotations

import logging
from datetime import datetime

from .models import Item
from .rag import format_context
from .workspace import Workspace

audit = logging.getLogger("lensax.audit")


def _task_sort_key(i: Item):
    return (i.priority, i.at or datetime.max)


async def morning_briefing(ws: Workspace, user_id: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    user = ws.user(user_id)
    profile = ws.profile_for(user)

    meetings = ws.today_meetings(user_id, now)
    tasks = sorted(ws.items(user_id, "task"), key=_task_sort_key)
    replies = sorted([i for i in ws.items(user_id) if i.needs_reply], key=_task_sort_key)
    fyi = [i for i in ws.items(user_id) if i.kind in ("mail", "message") and not i.needs_reply]

    # 오늘의 집중 3가지: 우선순위 높은 일 + 회신 필요 + 가장 가까운 회의 준비
    focus: list[str] = []
    if meetings:
        focus.append(f"{meetings[0].at:%H:%M} '{meetings[0].title}' 회의 준비")
    focus += [f"{t.meta.get('due', '')} 마감: {t.title} ({t.id.split(':')[1]})".strip() for t in tasks if t.priority <= 2]
    focus += [f"회신: {r.title} ({r.sender})" for r in replies]
    focus = focus[:3]

    lines = [
        f"사용자: {user.name} ({profile.name})",
        f"브리핑 관점: {profile.briefing_focus}",
        "오늘 회의: " + "; ".join(f"{m.at:%H:%M} {m.title}" for m in meetings) if meetings else "오늘 회의: 없음",
        "할 일: " + "; ".join(f"[P{t.priority}] {t.title} (마감 {t.meta.get('due', '?')})" for t in tasks[:5]),
        "회신 필요: " + "; ".join(f"{r.title} - {r.sender}" for r in replies[:5]),
    ]
    fallback = (
        f"{user.name}님, 좋은 아침입니다. 오늘 회의 {len(meetings)}건, 할 일 {len(tasks)}건, "
        f"회신이 필요한 메시지 {len(replies)}건이 있습니다. "
        + (f"가장 먼저 {focus[0]}부터 하시죠." if focus else "")
    )
    spoken = await ws.llm.chat(
        profile.system_prompt,
        "아래 정보를 바탕으로 출근한 사용자에게 들려줄 아침 브리핑을 3문장 이내로 말해줘. 가장 먼저 할 일 하나를 추천해줘.\n\n"
        + "\n".join(lines),
        fallback=fallback,
    )
    return {
        "user": {"id": user.id, "name": user.name, "department": profile.name},
        "spoken": spoken,
        "focus": focus,
        "meetings": [m.to_dict() for m in meetings],
        "tasks": [t.to_dict() for t in tasks],
        "needs_reply": [r.to_dict() for r in replies],
        "fyi": [f.to_dict() for f in fyi],
    }


async def ask(ws: Workspace, user_id: str, question: str, extra_context: str = "") -> dict:
    user = ws.user(user_id)
    profile = ws.profile_for(user)
    hits = ws.docs.search(question, scopes=profile.doc_scopes, k=3)
    work = "\n".join(i.short() for i in ws.items(user_id))[:1200]
    prompt = (
        f"[참고 문서]\n{format_context(hits)}\n\n"
        f"[내 업무 현황]\n{work}\n\n"
        + (f"[현재 상황]\n{extra_context}\n\n" if extra_context else "")
        + f"[질문]\n{question}"
    )
    fallback = (
        "관련 문서에서 찾은 내용입니다: " + " / ".join(f"{h.chunk.heading}: {h.chunk.text[:120]}" for h in hits[:2])
        + f" (출처: {', '.join(sorted({h.chunk.doc for h in hits}))})"
        if hits else "관련된 사내 문서를 찾지 못했습니다. 확인이 필요합니다."
    )
    answer = await ws.llm.chat(profile.system_prompt, prompt, fallback=fallback)
    return {"answer": answer, "sources": [h.to_dict() for h in hits]}


async def draft_reply(ws: Workspace, user_id: str, item_id: str, intent: str = "") -> dict:
    user = ws.user(user_id)
    profile = ws.profile_for(user)
    item = ws.find_item(user_id, item_id)
    if not item:
        raise KeyError(item_id)
    hits = ws.docs.search(item.title + " " + item.body, scopes=profile.doc_scopes, k=3)
    prompt = (
        f"[참고 문서]\n{format_context(hits)}\n\n"
        f"[받은 {item.kind}]\n보낸 사람: {item.sender}\n제목: {item.title}\n내용: {item.body}\n\n"
        f"[요청]\n{user.name} 이름으로 보낼 답장 초안을 작성해줘. 참고 문서의 사실만 사용하고, 모르는 것은 '확인 후 회신'으로 처리해."
        + (f" 답장 방향: {intent}" if intent else "")
    )
    fallback = (
        f"{item.sender}님, 안녕하세요. {user.name}입니다.\n"
        f"'{item.title}' 관련해서 확인해 보니 "
        + (hits[0].chunk.text.split("\n")[0][:150] if hits else "관련 내용 확인 후 다시 회신드리겠습니다.")
        + "\n감사합니다."
    )
    draft = await ws.llm.chat(profile.system_prompt, prompt, max_tokens=500, fallback=fallback)
    return {"item": item.to_dict(), "draft": draft, "sources": [h.to_dict() for h in hits]}


# 이런 말이 들어가면 '보고 있는 것'에 대한 질문으로 보고 사진과 함께 비전 모델에 보낸다 (bridge/app.py와 같은 목록)
VISUAL_WORDS = ("이거", "이건", "이게", "저거", "저건", "여기", "이 문서", "이 화면", "보이는", "보여", "읽어",
                "화면", "사진", "봐", "뭐라고 써", "적혀")


def is_visual(text: str) -> bool:
    return any(w in text for w in VISUAL_WORDS)


DEFAULT_LOOK_QUESTION = "지금 내가 보고 있는 것을 업무 관점에서 짧게 설명하고, 문서라면 핵심만 요약해줘."


async def look(ws: Workspace, user_id: str, image: bytes, question: str = "") -> dict:
    """안경 카메라 사진 + (선택) 음성 질문에 답한다.

    사진은 메모리에서만 처리하고 저장하지 않는다 (보안 원칙). 감사 로그에는 메타데이터만 남긴다.
    """
    user = ws.user(user_id)
    profile = ws.profile_for(user)
    q = question.strip() or DEFAULT_LOOK_QUESTION
    hits = ws.docs.search(question, scopes=profile.doc_scopes, k=2) if question.strip() else []
    prompt = q + (f"\n\n[참고 문서]\n{format_context(hits, 1000)}" if hits else "")
    answer = await ws.llm.vision(profile.system_prompt, prompt, image)
    audit.info("look user=%s bytes=%d question=%r", user_id, len(image), q[:80])
    return {"answer": answer, "question": q, "sources": [h.to_dict() for h in hits]}
