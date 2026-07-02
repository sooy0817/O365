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
        self.responses = list(
            responses or [{"success": True, "payload": {"type": "text", "data": {}}}]
        )
        self.calls = []
        self.clarified_calls = []
        self.clarification_contexts = []
        self.llm = None

    async def run(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)

    async def execute_clarified_request(
        self,
        user_id,
        access_token,
        target_tool,
        arguments,
    ):
        self.clarified_calls.append(
            {
                "user_id": user_id,
                "access_token": access_token,
                "target_tool": target_tool,
                "arguments": arguments,
            }
        )
        return self.responses.pop(0)

    def set_clarification_context(self, thread_id, context):
        self.clarification_contexts.append(
            {"thread_id": thread_id, "context": dict(context or {})}
        )


class FakeClarificationResolver:
    async def resolve(self, user_message, pending):
        return ClarificationResolution(
            decision=ClarificationDecision.RESOLVED,
            selected_option_id="bid",
            confidence=1.0,
            reason="test",
        )


class ReaskingClarificationResolver:
    async def resolve(self, user_message, pending):
        return ClarificationResolution(
            decision=ClarificationDecision.REASK,
            confidence=0.0,
            reason="test",
        )


class ThisMonthClarificationResolver:
    async def resolve(self, user_message, pending):
        return ClarificationResolution(
            decision=ClarificationDecision.RESOLVED,
            selected_option_id="this_month",
            confidence=1.0,
            reason="test",
        )


def clarification_response():
    return {
        "success": True,
        "payload": {
            "type": "clarification_required",
            "message": "어떤 마감 일정인가요?",
            "data": {
                "pending_clarification": {
                    "original_message": "마감 일정 보여줘",
                    "target_tool": "filter_sales_projects",
                    "base_arguments": {},
                    "question": "어떤 마감 일정인가요?",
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
            question="어떤 마감 일정인가요?",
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

    def test_soft_match_accepts_longer_natural_phrase(self):
        now = datetime.now(timezone.utc)
        pending = PendingClarification(
            clarification_id="c1",
            domain=AgentDomain.SALES,
            original_message="전체 영업 현황 요약해줘",
            target_tool="get_sales_summary",
            question="전체 영업 현황 요약에 포함할 내용을 선택해 주세요.",
            options=[
                ClarificationOption(id="amount", label="사업금액"),
                ClarificationOption(id="status", label="상태별 현황"),
                ClarificationOption(id="all", label="모두 포함"),
            ],
            created_at=now,
            expires_at=now + timedelta(minutes=10),
        )

        matched = ClarificationResolver._soft_match("상태별 현황 요약", pending)

        self.assertIsNotNone(matched)
        self.assertEqual(matched.selected_option_id, "status")

    def test_sales_pending_clarification_detects_full_new_request(self):
        now = datetime.now(timezone.utc)
        pending = PendingClarification(
            clarification_id="c1",
            domain=AgentDomain.SALES,
            original_message="최근에 계약한 사업 뭐가 있어?",
            target_tool="query_sales_projects",
            question="어떤 기간으로 볼까요?",
            options=[],
            created_at=now,
            expires_at=now + timedelta(minutes=10),
        )

        self.assertTrue(
            O365Orchestrator._looks_like_new_request_during_clarification(
                user_message="다음주 제안 제출 예정 사업 중에서 사업금액 큰 순으로 정리해줘",
                pending=pending,
            )
        )
        self.assertFalse(
            O365Orchestrator._looks_like_new_request_during_clarification(
                user_message="오늘 기준으로",
                pending=pending,
            )
        )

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
        self.assertEqual(len(sales.clarified_calls), 0)
        self.assertEqual(
            sales.clarification_contexts[-1]["context"]["arguments"]["deadline_type"],
            "bid",
        )

    async def test_sales_clarification_can_ask_a_second_question(self):
        second_clarification = clarification_response()
        second_clarification["payload"]["data"]["pending_clarification"][
            "original_message"
        ] = "특정 유형의 사업"
        sales = FakeAgent([clarification_response(), second_clarification])
        fallback = FakeAgent()
        orchestrator = O365Orchestrator(
            router=FakeRouter(),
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

        await orchestrator.run(
            user_id="user",
            user_message="선금 못 받은 사업 보여줘",
            access_token="token",
            conversation_id="conversation",
        )
        response = await orchestrator.run(
            user_id="user",
            user_message="특정 유형의 사업",
            access_token="token",
            conversation_id="conversation",
        )

        self.assertEqual(response["payload"]["type"], "clarification_required")
        pending, expired = orchestrator.pending_clarifications.get_with_status(
            "WEB_TAB:conversation"
        )
        self.assertFalse(expired)
        self.assertIsNotNone(pending)
        self.assertEqual(pending.original_message, "특정 유형의 사업")

    async def test_sales_clarification_accepts_free_text_today_answer(self):
        completed = {
            "success": True,
            "payload": {"type": "sales_project_list", "data": {"projects": []}},
        }
        clarification = clarification_response()
        clarification["payload"]["data"]["pending_clarification"]["allow_free_text"] = True
        clarification["payload"]["data"]["pending_clarification"]["expected_slot"] = "list_scope"
        clarification["payload"]["data"]["pending_clarification"]["base_arguments"] = {
            "date_field": "contract_date",
            "top": 5,
            "sort_direction": "desc",
        }
        sales = FakeAgent([clarification, completed])
        fallback = FakeAgent()
        orchestrator = O365Orchestrator(
            router=FakeRouter(),
            calendar_agent=fallback,
            general_agent=fallback,
            todo_agent=fallback,
            lists_agent=fallback,
            sales_agent=sales,
            notification_agent=fallback,
            document_agent=fallback,
            pending_clarification_store=PendingClarificationStore(),
            clarification_resolver=ReaskingClarificationResolver(),
        )

        first = await orchestrator.run(
            user_id="user",
            user_message="최근에 계약한 사업 뭐가 있어? 최신순으로 5개만",
            access_token="token",
            conversation_id="conversation",
        )
        second = await orchestrator.run(
            user_id="user",
            user_message="오늘",
            access_token="token",
            conversation_id="conversation",
        )

        self.assertEqual(first["payload"]["type"], "clarification_required")
        self.assertEqual(second["payload"]["type"], "sales_project_list")
        self.assertEqual(len(sales.calls), 2)
        self.assertTrue(sales.clarification_contexts)
        context = sales.clarification_contexts[-1]["context"]
        self.assertEqual(context["expected_slot"], "list_scope")
        self.assertIn("arguments", context)
        self.assertNotIn("date_from", context["arguments"])
        self.assertIn("date_to", context["arguments"])

    async def test_sales_clarification_today_free_text_overrides_selected_month_option(self):
        completed = {
            "success": True,
            "payload": {"type": "sales_project_list", "data": {"projects": []}},
        }
        clarification = clarification_response()
        pending = clarification["payload"]["data"]["pending_clarification"]
        pending["allow_free_text"] = True
        pending["expected_slot"] = "list_scope"
        pending["base_arguments"] = {
            "date_field": "contract_date",
            "top": 5,
            "sort_direction": "desc",
        }
        pending["options"] = [
            {
                "id": "this_month",
                "label": "이번 달",
                "arguments_patch": {"period": "this_month"},
            },
            {
                "id": "last_month",
                "label": "지난달",
                "arguments_patch": {"period": "last_month"},
            },
        ]
        sales = FakeAgent([clarification, completed])
        fallback = FakeAgent()
        orchestrator = O365Orchestrator(
            router=FakeRouter(),
            calendar_agent=fallback,
            general_agent=fallback,
            todo_agent=fallback,
            lists_agent=fallback,
            sales_agent=sales,
            notification_agent=fallback,
            document_agent=fallback,
            pending_clarification_store=PendingClarificationStore(),
            clarification_resolver=ThisMonthClarificationResolver(),
        )

        await orchestrator.run(
            user_id="user",
            user_message="최근에 계약한 사업 뭐가 있어? 최신순으로 5개만",
            access_token="token",
            conversation_id="conversation",
        )
        response = await orchestrator.run(
            user_id="user",
            user_message="오늘 기준으로",
            access_token="token",
            conversation_id="conversation",
        )

        self.assertEqual(response["payload"]["type"], "sales_project_list")
        context = sales.clarification_contexts[-1]["context"]
        arguments = context["arguments"]
        self.assertEqual(arguments["period"], "this_month")
        self.assertNotIn("date_from", arguments)
        self.assertIn("date_to", arguments)
        self.assertEqual(arguments["top"], 5)
        self.assertEqual(arguments["sort_direction"], "desc")


if __name__ == "__main__":
    unittest.main()
