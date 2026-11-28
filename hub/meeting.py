"""회의 모드: 발화 기록 → 실시간 참고 정보 추천 → 종료 시 회의록 생성."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from .rag import Hit, format_context
from .workspace import Workspace

DECISION = re.compile(r"(결정|확정|하기로 (했|합)|으로 가죠|로 갑시다|합의)")
ACTION = re.compile(r"(까지|담당|해 ?주세요|하겠습니다|할게요|부탁)")
HINT_MIN_SCORE = 4.0  # 이 점수를 넘는 문서만 회의 중에 '참고 정보'로 띄운다


@dataclass
class Segment:
    at: datetime
    speaker: str
    text: str


@dataclass
class MeetingSession:
    id: str
    title: str
    owner: str
    participants: list[str]
    started: datetime = field(default_factory=datetime.now)
    ended: datetime | None = None
    segments: list[Segment] = field(default_factory=list)
    shown_hints: set[str] = field(default_factory=set)
    minutes: str | None = None

    def transcript(self, last: int | None = None) -> str:
        segs = self.segments[-last:] if last else self.segments
        return "\n".join(f"[{s.at:%H:%M}] {s.speaker}: {s.text}" for s in segs)


class MeetingManager:
    def __init__(self, ws: Workspace):
        self.ws = ws
        self.sessions: dict[str, MeetingSession] = {}

    def start(self, owner: str, title: str, participants: list[str] | None = None) -> MeetingSession:
        s = MeetingSession(id=uuid.uuid4().hex[:8], title=title, owner=owner, participants=participants or [owner])
        self.sessions[s.id] = s
        return s

    def get(self, sid: str) -> MeetingSession:
        return self.sessions[sid]

    def add_segment(self, sid: str, speaker: str, text: str) -> list[Hit]:
        """발화를 기록하고, 새로 띄울 만한 참고 문서가 있으면 돌려준다."""
        s = self.get(sid)
        s.segments.append(Segment(datetime.now(), speaker, text))
        profile = self.ws.profile_for(self.ws.user(s.owner))
        hits = self.ws.docs.search(text, scopes=profile.doc_scopes, k=1, min_score=HINT_MIN_SCORE)
        fresh = [h for h in hits if f"{h.chunk.doc}#{h.chunk.heading}" not in s.shown_hints]
        for h in fresh:
            s.shown_hints.add(f"{h.chunk.doc}#{h.chunk.heading}")
        return fresh

    async def end(self, sid: str) -> MeetingSession:
        s = self.get(sid)
        s.ended = datetime.now()
        profile = self.ws.profile_for(self.ws.user(s.owner))
        decisions = [seg for seg in s.segments if DECISION.search(seg.text)]
        actions = [seg for seg in s.segments if ACTION.search(seg.text) and seg not in decisions]

        header = (
            f"# 회의록: {s.title}\n\n- 일시: {s.started:%Y-%m-%d %H:%M} ~ {s.ended:%H:%M}\n"
            f"- 참석: {', '.join(s.participants)}\n"
        )
        fallback = (
            "## 결정 사항\n" + ("\n".join(f"- {d.text}" for d in decisions) or "- (없음)")
            + "\n\n## 액션 아이템\n" + ("\n".join(f"- [ ] {a.speaker}: {a.text}" for a in actions) or "- (없음)")
            + "\n\n## 논의 요약\n" + "\n".join(f"- {seg.speaker}: {seg.text}" for seg in s.segments[:10])
        )
        refs = self.ws.docs.search(" ".join(seg.text for seg in s.segments), scopes=profile.doc_scopes, k=2)
        body = await self.ws.llm.chat(
            profile.system_prompt,
            "아래 회의 발화 기록으로 회의록을 마크다운으로 작성해줘. 섹션은 '## 결정 사항', '## 액션 아이템'(담당자, 기한), "
            "'## 미결 사항', '## 논의 요약' 순서. 기록에 없는 내용은 쓰지 마.\n\n"
            f"[참고 문서]\n{format_context(refs, 800)}\n\n[발화 기록]\n{s.transcript()[-4000:]}",
            max_tokens=800,
            fallback=fallback,
        )
        s.minutes = header + "\n" + body
        out = self.ws.settings.data_dir / "minutes"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{s.started:%Y%m%d_%H%M}_{s.id}.md").write_text(s.minutes, encoding="utf-8")
        return s
