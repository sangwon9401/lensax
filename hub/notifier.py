"""글래스로 실시간 알림을 보내는 부분 (WebSocket).

주기적으로 커넥터를 확인해서
- 곧 시작하는 회의 리마인더
- 새로 도착한 메일/메신저/지라
를 해당 사용자의 글래스로 밀어준다.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import WebSocket

from .workspace import Workspace

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, ws: Workspace):
        self.ws = ws
        self.clients: dict[str, set[WebSocket]] = defaultdict(set)
        self.seen: dict[str, set[str]] = defaultdict(set)
        self.reminded: dict[str, set[str]] = defaultdict(set)

    async def connect(self, user_id: str, sock: WebSocket) -> None:
        await sock.accept()
        first = not self.clients[user_id] and not self.seen[user_id]
        self.clients[user_id].add(sock)
        if first:  # 접속 시점에 이미 있던 항목은 브리핑으로 보여주므로 '새 알림'으로 취급하지 않는다
            self.seen[user_id] = {i.id for i in self.ws.items(user_id)}

    def disconnect(self, user_id: str, sock: WebSocket) -> None:
        self.clients[user_id].discard(sock)

    async def send(self, user_id: str, event: dict) -> None:
        dead = []
        for sock in list(self.clients.get(user_id, ())):
            try:
                await sock.send_json(event)
            except Exception:
                dead.append(sock)
        for d in dead:
            self.clients[user_id].discard(d)

    def pending_events(self, user_id: str, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now()
        events: list[dict] = []
        window = timedelta(minutes=self.ws.settings.meeting_reminder_minutes)
        for m in self.ws.today_meetings(user_id, now):
            if m.id not in self.reminded[user_id] and now <= m.at <= now + window:
                self.reminded[user_id].add(m.id)
                mins = max(0, int((m.at - now).total_seconds() // 60))
                events.append({"type": "meeting_reminder", "title": f"{mins}분 후 회의: {m.title}",
                               "body": f"{m.meta.get('room', '')} · {m.body}", "item": m.to_dict()})
        for i in self.ws.items(user_id):
            if i.kind == "meeting" or i.id in self.seen[user_id]:
                continue
            self.seen[user_id].add(i.id)
            label = {"mail": "새 메일", "message": "새 메시지", "task": "새 JIRA"}.get(i.kind, "알림")
            events.append({"type": "new_item", "title": f"{label}: {i.title}",
                           "body": f"{i.sender} · {i.body[:80]}", "item": i.to_dict()})
        return events

    async def tick(self) -> None:
        for user_id in [u for u, socks in self.clients.items() if socks]:
            for ev in self.pending_events(user_id):
                await self.send(user_id, ev)

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("notifier tick 실패")
            await asyncio.sleep(self.ws.settings.notifier_interval_sec)
