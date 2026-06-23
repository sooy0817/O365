import unittest
from datetime import datetime, timezone

from app.agent.confirmation.prompt import build_confirmation_prompt
from app.agent.confirmation.resolver import ConfirmationResolver
from app.agent.contracts import (
    AgentDomain,
    ConfirmationDecision,
    ConfirmationResolution,
    PendingAction,
)


def make_pending_action() -> PendingAction:
    return PendingAction(
        action_id="action-1",
        domain=AgentDomain.CALENDAR,
        action="create_calendar_event",
        arguments={"title": "프로젝트 회의", "start": "2026-06-24 14:00"},
        created_at=datetime.now(timezone.utc),
    )


class FakeStructuredModel:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def ainvoke(self, messages, config=None):
        self.calls.append({"messages": messages, "config": config})
        return self.result


class FakeLlm:
    def __init__(self, result):
        self.structured_model = FakeStructuredModel(result)

    def with_structured_output(self, schema):
        self.schema = schema
        return self.structured_model


class ConfirmationResolverTests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_structured_llm_decision(self):
        expected = ConfirmationResolution(
            decision=ConfirmationDecision.APPROVE,
            confidence=0.98,
            reason="사용자가 명확히 진행을 요청함",
        )
        llm = FakeLlm(expected)
        resolver = ConfirmationResolver(llm=llm)

        result = await resolver.resolve("좋습니다. 그대로 등록해주세요", make_pending_action())

        self.assertEqual(result, expected)
        self.assertIs(llm.schema, ConfirmationResolution)
        self.assertEqual(len(llm.structured_model.calls), 1)

    def test_prompt_marks_changed_or_added_requests_unknown(self):
        prompt = build_confirmation_prompt(make_pending_action())

        self.assertIn("UNKNOWN", prompt)
        self.assertIn("changes the subject", prompt)
        self.assertIn("modifies", prompt)
        self.assertIn("프로젝트 회의", prompt)


if __name__ == "__main__":
    unittest.main()
