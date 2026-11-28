"""커넥터 인터페이스.

실제 사내 시스템(Exchange/IMAP 메일, 사내 Jira, 그룹웨어 캘린더, 사내 메신저)은
이 인터페이스를 구현하는 클래스를 추가하는 방식으로 붙인다.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Item


class Connector(ABC):
    name: str = "base"

    @abstractmethod
    def fetch(self, user_id: str) -> list[Item]:
        """해당 사용자에게 보이는 항목들을 반환한다."""

    def push(self, item: Item, recipients: list[str]) -> None:  # pragma: no cover - 선택 구현
        """(데모용) 새 항목을 주입한다."""
        raise NotImplementedError
