import unittest
from datetime import datetime, timedelta, timezone

from app.agent.contracts import AgentDomain, PendingAction
from app.agent.pending_action_store import PendingActionStore


def make_action(now: datetime, expires_in_seconds: int = 60) -> PendingAction:
    return PendingAction(
        action_id="action-1",
        domain=AgentDomain.CALENDAR,
        action="create_calendar_event",
        arguments={"title": "회의", "start": "2026-06-24 14:00"},
        created_at=now,
        expires_at=now + timedelta(seconds=expires_in_seconds),
    )


class PendingActionStoreTests(unittest.TestCase):
    def test_claim_is_atomic_and_returns_action_only_once(self):
        now = datetime.now(timezone.utc)
        store = PendingActionStore()
        store.put("conversation", make_action(now))

        first = store.claim("conversation", now=now)
        second = store.claim("conversation", now=now)

        self.assertIsNotNone(first)
        self.assertIsNone(second)

    def test_expired_action_is_removed(self):
        now = datetime.now(timezone.utc)
        store = PendingActionStore()
        store.put("conversation", make_action(now, expires_in_seconds=1))

        result = store.get(
            "conversation",
            now=now + timedelta(seconds=2),
        )

        self.assertIsNone(result)
        self.assertIsNone(store.claim("conversation", now=now))

    def test_expired_status_is_reported_once(self):
        now = datetime.now(timezone.utc)
        store = PendingActionStore()
        store.put("conversation", make_action(now, expires_in_seconds=-1))

        action, expired = store.get_with_status("conversation", now=now)
        next_action, next_expired = store.get_with_status("conversation", now=now)

        self.assertIsNone(action)
        self.assertTrue(expired)
        self.assertIsNone(next_action)
        self.assertFalse(next_expired)

    def test_new_action_replaces_previous_confirmation(self):
        now = datetime.now(timezone.utc)
        store = PendingActionStore()
        first = make_action(now)
        second = first.model_copy(
            update={
                "action_id": "action-2",
                "arguments": {"title": "새 회의"},
            }
        )

        store.put("conversation", first)
        store.put("conversation", second)

        self.assertEqual(store.get("conversation").action_id, "action-2")


if __name__ == "__main__":
    unittest.main()
