"""허브의 전역 상태: 사용자, 프로필, 커넥터, 문서 인덱스, LLM."""
from __future__ import annotations

from datetime import datetime

import yaml

from .config import Settings
from .connectors import Connector, MockConnector
from .llm import LLM
from .models import Item, User
from .profiles import Profile, load_profiles
from .rag import DocIndex


class Workspace:
    def __init__(self, settings: Settings):
        self.settings = settings
        d = settings.data_dir
        users = yaml.safe_load((d / "users.yaml").read_text(encoding="utf-8"))["users"]
        self.users: dict[str, User] = {u["id"]: User(**u) for u in users}
        self.profiles: dict[str, Profile] = load_profiles(settings.profiles_dir)
        self.connectors: dict[str, Connector] = {
            "calendar": MockConnector("calendar", "meeting", d / "mock" / "calendar.json"),
            "jira": MockConnector("jira", "task", d / "mock" / "jira.json"),
            "mail": MockConnector("mail", "mail", d / "mock" / "mail.json"),
            "messenger": MockConnector("messenger", "message", d / "mock" / "messenger.json"),
        }
        self.docs = DocIndex(d / "docs")
        self.llm = LLM(settings)

    def user(self, user_id: str) -> User:
        if user_id not in self.users:
            raise KeyError(user_id)
        return self.users[user_id]

    def profile_for(self, user: User) -> Profile:
        return self.profiles.get(user.department) or self.profiles["default"]

    def items(self, user_id: str, kind: str | None = None) -> list[Item]:
        out: list[Item] = []
        for c in self.connectors.values():
            out.extend(c.fetch(user_id))
        if kind:
            out = [i for i in out if i.kind == kind]
        return out

    def find_item(self, user_id: str, item_id: str) -> Item | None:
        return next((i for i in self.items(user_id) if i.id == item_id), None)

    def today_meetings(self, user_id: str, now: datetime | None = None) -> list[Item]:
        now = now or datetime.now()
        ms = [m for m in self.items(user_id, "meeting") if m.at and m.at.date() == now.date() and (m.end or m.at) >= now]
        return sorted(ms, key=lambda m: m.at)
