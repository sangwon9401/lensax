from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Item:
    """모든 커넥터(메일, 지라, 캘린더, 메신저)가 반환하는 공통 단위."""

    id: str
    source: str          # mail | jira | calendar | messenger
    kind: str            # mail | task | meeting | message
    title: str
    body: str = ""
    at: datetime | None = None       # 수신/시작/마감 시각
    end: datetime | None = None      # 회의 종료 시각
    sender: str = ""
    priority: int = 3    # 1(높음) ~ 5(낮음)
    needs_reply: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["at"] = self.at.isoformat() if self.at else None
        d["end"] = self.end.isoformat() if self.end else None
        return d

    def short(self) -> str:
        t = self.at.strftime("%H:%M") if self.at else "--:--"
        who = f" ({self.sender})" if self.sender else ""
        return f"[{self.source}] {t} {self.title}{who}"


@dataclass
class User:
    id: str
    name: str
    department: str
    email: str = ""
