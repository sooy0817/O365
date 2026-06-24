import unittest
from datetime import datetime, timedelta, timezone

from app.agent.clarification.resolver import ClarificationResolver
from app.agent.contracts import (
    AgentDomain,
    ClarificationDecision,
    ClarificationOption,
    ClarificationResolution,
    PendingClarification,
    RouteDecision,
)
from app.agent.orchestrator import O365Orchestrator
from app.agent.pending_clarification_store import PendingClarificationStore


class FakeRouter:
    def __init__(self):
        self.calls = []

    async def route(self, user_message, active_domain=None):
        self.calls.append(user_message)
        return RouteDecision(
            domain=AgentDomain.SALES,
            confidence=1.0,
            reason="test",
        )


class FakeAgent:
    execution_tool_names = set()

    def __init__(self, responses=None):
        self.responses = list(responses or [{"success": True, "payload": {"type": "text", "data": {}}}])
        self.calls = []

    async def run(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


class FakeClarificationResolver:
    async def resolve(self, user_message, pending):
        return ClarificationResolution(
            decision=ClarificationDecision.RESOLVED,
            selected_option_id="bid",
            confidence=1.0,
            reason="test",
        )


def clarification_response():
    return {
        "success": True,
        "payload": {
            "type": "clarification_required",
            "message": "어떤 마감인가요?",
            "data": {
                "pending_clarification": {
                    "original_message": "마감 일정 보여줘",
                    "target_tool": "filter_sales_projects",
                    "base_arguments": {},
                    "question": "어떤 마감인가요?",
                    "options": [
                        {
                            "id": "bid",
                            "label": "입찰 마감",
                            "arguments_patch": {"deadline_type": "bid"},
                        },
                        {
                            "id": "proposal",
                            "label": "제안서 제출",
                            "arguments_patch": {"deadline_type": "proposal"},
                        },
                    ],
                }
            },
        },
    }


class ClarificationTests(unittest.IsolatedAsyncioTestCase):
    def test_exact_option_label_and_number_are_resolved_without_llm(self):
        now = datetime.now(timezone.utc)
        pending = PendingClarification(
            clarification_id="c1",
            domain=AgentDomain.SALES,
            original_message="마감 일정",
            target_tool="filter_sales_projects",
            question="어떤 마감인가요?",
            options=[
                ClarificationOption(id="bid", label="입찰 마감"),
                ClarificationOption(id="proposal", label="제안서 제출"),
            ],
            created_at=now,
            expires_at=now + timedelta(minutes=10),
        )

        by_label = ClarificationResolver._exact_match("입찰 마감", pending)
        by_number = ClarificationResolver._exact_match("2", pending)

        self.assertEqual(by_label.selected_option_id, "bid")
        self.assertEqual(by_number.selected_option_id, "proposal")

    async def test_orchestrator_stores_and_resumes_clarification(self):
        completed = {
            "success": True,
            "payload": {"type": "sales_project_list", "data": {"projects": []}},
        }
        sales = FakeAgent([clarification_response(), completed])
        fallback = FakeAgent()
        router = FakeRouter()
        orchestrator = O365Orchestrator(
            router=router,
            calendar_agent=fallback,
            general_agent=fallback,
            todo_agent=fallback,
            lists_agent=fallback,
            sales_agent=sales,
            notification_agent=fallback,
            document_agent=fallback,
            pending_clarification_store=PendingClarificationStore(),
            clarification_resolver=FakeClarificationResolver(),
        )

        first = await orchestrator.run(
            user_id="user",
            user_message="마감 일정 보여줘",
            access_token="token",
            conversation_id="conversation",
        )
        second = await orchestrator.run(
            user_id="user",
            user_message="입찰 마감",
            access_token="token",
            conversation_id="conversation",
        )

        self.assertEqual(first["payload"]["type"], "clarification_required")
        self.assertEqual(second["payload"]["type"], "sales_project_list")
        self.assertEqual(len(router.calls), 1)
        self.assertEqual(len(sales.calls), 2)
        self.assertIn("마감 일정 보여줘", sales.calls[1]["user_message"])
        self.assertIn("입찰 마감", sales.calls[1]["user_message"])


if __name__ == "__main__":
    unittest.main()
