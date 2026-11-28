"""JSON 파일 기반 목(mock) 커넥터.

시각은 "HH:MM"(오늘) 또는 "+30m"/"-2h"(지금 기준 상대 시각)로 적는다.
덕분에 데모 데이터가 날짜와 상관없이 항상 '오늘' 기준으로 동작한다.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from ..models import Item
from .base import Connector

_REL = re.compile(r"^([+-])(\d+)([mhd])$")


def parse_time(value: str | None, now: datetime | None = None) -> datetime | None:
    if not value:
        return None
    now = now or datetime.now()
    m = _REL.match(value)
    if m:
        sign, num, unit = m.groups()
        delta = {"m": timedelta(minutes=int(num)), "h": timedelta(hours=int(num)), "d": timedelta(days=int(num))}[unit]
        return now + delta if sign == "+" else now - delta
    if re.match(r"^\d{1,2}:\d{2}$", value):
        h, mi = map(int, value.split(":"))
        return now.replace(hour=h, minute=mi, second=0, microsecond=0)
    return datetime.fromisoformat(value)


class MockConnector(Connector):
    def __init__(self, name: str, kind: str, path: Path):
        self.name = name
        self.kind = kind
        self.path = path
        self._loaded_at = datetime.now()
        self._raw: list[dict] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        self._items = [self._to_item(r) for r in self._raw]
        self._injected: list[tuple[Item, list[str]]] = []

    def _to_item(self, r: dict) -> Item:
        return Item(
            id=f"{self.name}:{r['id']}",
            source=self.name,
            kind=self.kind,
            title=r.get("title", ""),
            body=r.get("body", ""),
            at=parse_time(r.get("at"), self._loaded_at),
            end=parse_time(r.get("end"), self._loaded_at),
            sender=r.get("from", ""),
            priority=int(r.get("priority", 3)),
            needs_reply=bool(r.get("needs_reply", False)),
            meta={"to": r.get("to", ["*"]), **r.get("meta", {})},
        )

    def fetch(self, user_id: str) -> list[Item]:
        out = [i for i in self._items if "*" in i.meta["to"] or user_id in i.meta["to"]]
        out += [i for i, rcpt in self._injected if "*" in rcpt or user_id in rcpt]
        return out

    def push(self, item: Item, recipients: list[str]) -> None:
        item.meta.setdefault("to", recipients)
        self._injected.append((item, recipients))
