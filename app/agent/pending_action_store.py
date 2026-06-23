from datetime import datetime, timezone
from threading import Lock

from app.agent.contracts import PendingAction


class PendingActionStore:
    def __init__(self):
        self._actions: dict[str, PendingAction] = {}
        self._lock = Lock()

    def put(self, conversation_key: str, action: PendingAction) -> None:
        with self._lock:
            self._actions[conversation_key] = action

    def get(
        self,
        conversation_key: str,
        now: datetime | None = None,
    ) -> PendingAction | None:
        now = now or datetime.now(timezone.utc)
        with self._lock:
            action = self._actions.get(conversation_key)
            if action is None:
                return None
            if action.expires_at is not None and action.expires_at <= now:
                self._actions.pop(conversation_key, None)
                return None
            return action

    def claim(
        self,
        conversation_key: str,
        now: datetime | None = None,
    ) -> PendingAction | None:
        now = now or datetime.now(timezone.utc)
        with self._lock:
            action = self._actions.pop(conversation_key, None)
            if action is None:
                return None
            if action.expires_at is not None and action.expires_at <= now:
                return None
            return action

    def get_with_status(
        self,
        conversation_key: str,
        now: datetime | None = None,
    ) -> tuple[PendingAction | None, bool]:
        """Return the current action and whether an expired action was removed."""
        now = now or datetime.now(timezone.utc)
        with self._lock:
            action = self._actions.get(conversation_key)
            if action is None:
                return None, False
            if action.expires_at is not None and action.expires_at <= now:
                self._actions.pop(conversation_key, None)
                return None, True
            return action, False

    def cancel(self, conversation_key: str) -> PendingAction | None:
        with self._lock:
            return self._actions.pop(conversation_key, None)
