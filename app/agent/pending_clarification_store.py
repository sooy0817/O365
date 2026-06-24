from datetime import datetime, timezone
from threading import Lock

from app.agent.contracts import PendingClarification


class PendingClarificationStore:
    def __init__(self):
        self._clarifications: dict[str, PendingClarification] = {}
        self._lock = Lock()

    def put(self, conversation_key: str, clarification: PendingClarification) -> None:
        with self._lock:
            self._clarifications[conversation_key] = clarification

    def get_with_status(
        self,
        conversation_key: str,
        now: datetime | None = None,
    ) -> tuple[PendingClarification | None, bool]:
        now = now or datetime.now(timezone.utc)
        with self._lock:
            clarification = self._clarifications.get(conversation_key)
            if clarification is None:
                return None, False
            if clarification.expires_at is not None and clarification.expires_at <= now:
                self._clarifications.pop(conversation_key, None)
                return None, True
            return clarification, False

    def claim(
        self,
        conversation_key: str,
        now: datetime | None = None,
    ) -> PendingClarification | None:
        now = now or datetime.now(timezone.utc)
        with self._lock:
            clarification = self._clarifications.pop(conversation_key, None)
            if clarification is None:
                return None
            if clarification.expires_at is not None and clarification.expires_at <= now:
                return None
            return clarification

    def cancel(self, conversation_key: str) -> PendingClarification | None:
        with self._lock:
            return self._clarifications.pop(conversation_key, None)
