import unittest

from app.agent.domains.sales.graph import SalesGraphRunner, SalesGraphState
from app.agent.domains.sales.tool_router import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)


class SalesGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_execute_query_engine_parses_json_string_tool_response(self):
        class FakeTool:
            name = "query_sales_projects"

            async def ainvoke(self, arguments):
                return (
                    '{"success": true, "payload": {"type": "sales_project_list", '
                    '"title": "ok", "message": "done", "data": {"count": 1}}}'
                )

        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="3일 내로 입찰 마감인 사업 알려줘",
            thread_id="t1",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={
                    "date_field": "bid_due_date",
                    "within_days": 3,
                },
                confidence=1.0,
                reason="test",
            ),
            selected_tools=[FakeTool()],
            execution_mode="direct_query_engine",
            query_spec={
                "arguments": {
                    "date_field": "bid_due_date",
                    "within_days": 3,
                },
                "filter_keys": ["date_field", "within_days"],
            },
        )

        result = await runner.execute_query_engine(state)

        self.assertEqual(result["payload"]["type"], "sales_project_list")
        self.assertTrue(result["success"])

    async def test_normalize_query_scope_maps_legacy_bid_due_arguments(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="3일 내로 입찰 마감인 사업 알려줘",
            thread_id="t2",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={
                    "bid_due_within_days": 3,
                    "top": 20,
                },
                confidence=1.0,
                reason="test",
            ),
        )

        normalized = await runner.normalize_query_scope(state)

        self.assertEqual(normalized.decision.arguments["date_field"], "bid_due_date")
        self.assertEqual(normalized.decision.arguments["within_days"], 3)
        self.assertNotIn("bid_due_within_days", normalized.decision.arguments)

    def test_normalize_query_scope_maps_date_field_alias(self):
        normalized = SalesGraphRunner._normalize_query_arguments(
            {"date_field": "bid_deadline", "within_days": 3}
        )

        self.assertEqual(normalized["date_field"], "bid_due_date")
        self.assertEqual(normalized["within_days"], 3)

    def test_normalize_query_scope_keeps_installment_filters(self):
        normalized = SalesGraphRunner._normalize_query_arguments(
            {"installment_type": "advance", "uncollected_only": True}
        )

        self.assertEqual(normalized["installment_type"], "advance")
        self.assertTrue(normalized["uncollected_only"])

    def test_group_summary_execution_mode_is_selected(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.GROUP_SUMMARY,
            intent=SalesExecutionIntent.GROUP_SUMMARY,
            response_mode=SalesResponseMode.GROUP_SUMMARY,
            arguments={"group_by": "department"},
            confidence=1.0,
            reason="test",
        )

        mode = SalesGraphRunner._execution_mode_for(decision, [object()])

        self.assertEqual(mode, "direct_group_engine")

    def test_project_lookup_execution_mode_is_selected(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.PROJECT_LOOKUP,
            intent=SalesExecutionIntent.PROJECT_LOOKUP,
            response_mode=SalesResponseMode.DETAIL,
            arguments={
                "project_name": "서울시설공단 유지보수사업",
                "requested_fields": ["business_amount", "bid_due_date"],
            },
            confidence=1.0,
            reason="test",
        )

        mode = SalesGraphRunner._execution_mode_for(decision, [object()])

        self.assertEqual(mode, "direct_project_lookup")

    async def test_project_lookup_ambiguous_result_becomes_hitl(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.PROJECT_LOOKUP,
            intent=SalesExecutionIntent.PROJECT_LOOKUP,
            response_mode=SalesResponseMode.DETAIL,
            arguments={"project_name": "서울시설공단 사업", "requested_fields": ["business_amount"]},
            confidence=0.8,
            reason="test",
        )
        state = SalesGraphState(
            user_message="서울시설공단 사업 금액 알려줘",
            thread_id="lookup",
            planning_context={},
            tools=[],
            decision=decision,
            execution_mode="direct_project_lookup",
            lookup_spec=decision.arguments,
            raw_result={
                "status": "ambiguous",
                "match_type": "fuzzy",
                "query": "서울시설공단 사업",
                "requested_fields": ["business_amount"],
                "candidates": [
                    {"project_id": "A", "project_name": "서울시설공단 유지보수사업"},
                    {"project_id": "B", "project_name": "서울시설공단 통합관제사업"},
                ],
            },
        )

        resolved = await runner.resolve_project_lookup_result(state)

        self.assertEqual(resolved.raw_result["payload"]["type"], "clarification_required")
        pending = resolved.raw_result["payload"]["data"]["pending_clarification"]
        self.assertEqual(pending["target_tool"], "resolve_sales_project")
        self.assertEqual(len(pending["options"]), 2)

    async def test_followup_scope_merges_previous_filters_with_new_filters(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments={"period": "this_month"},
            continue_previous_scope=True,
            confidence=1.0,
            reason="follow-up",
        )
        state = SalesGraphState(
            user_message="이번 달만",
            thread_id="thread",
            planning_context={
                "previous_query_context": {
                    "arguments": {"department": "솔루션영업팀"}
                }
            },
            tools=[],
            decision=decision,
        )

        merged = await runner.merge_previous_scope(state)

        self.assertEqual(
            merged.decision.arguments,
            {"department": "솔루션영업팀", "period": "this_month"},
        )


if __name__ == "__main__":
    unittest.main()
