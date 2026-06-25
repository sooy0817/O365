import unittest

from app.agent.domains.sales.graph import SalesGraphRunner, SalesGraphState
from app.agent.domains.sales.tool_router import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesMetricSpec,
    SalesPlanStatus,
    SalesQuestionResponseShape,
    SalesQuestionUnderstanding,
    SalesResponseMode,
    SalesToolName,
)


class SalesGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_understand_question_runs_before_planning_and_stores_state(self):
        class FakeRouter:
            async def understand(self, user_message, planning_context):
                return SalesQuestionUnderstanding(
                    response_shape=SalesQuestionResponseShape.PROJECT_FIELD_ANSWER,
                    project_name_candidate="누리소프트 SI사업",
                    requested_fields=["business_amount"],
                    confidence=0.91,
                    reason="특정 사업의 사업금액 질문",
                )

        runner = SalesGraphRunner(
            llm=None,
            tool_router=FakeRouter(),
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="누리소프트 SI사업에서 사업금액은 얼마야?",
            thread_id="understanding",
            planning_context={},
            tools=[],
        )

        understood = await runner.understand_question(state)

        self.assertIsNotNone(understood.understanding)
        self.assertEqual(
            understood.understanding.response_shape,
            SalesQuestionResponseShape.PROJECT_FIELD_ANSWER,
        )
        self.assertEqual(understood.understanding.project_name_candidate, "누리소프트 SI사업")
        self.assertEqual(understood.understanding.requested_fields, ["business_amount"])

    async def test_semantic_metric_frame_maps_collection_expected_amount_to_revenue_tool(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="이번 달 받을 돈 합계 알려줘",
            thread_id="semantic-map",
            planning_context={},
            tools=[],
            understanding=SalesQuestionUnderstanding(
                response_shape=SalesQuestionResponseShape.DIRECT_METRIC_ANSWER,
                metric=SalesMetricSpec(
                    category="collection",
                    target="expected_amount",
                    aggregation="sum",
                    timing="expected",
                ),
                temporal_scope={"period": "this_month"},
                confidence=0.9,
                reason="수금 예정 금액 합계 질문",
            ),
        )

        normalized = await runner.normalize_semantic_frame(state)
        mapped = await runner.map_semantic_intent(normalized)

        self.assertEqual(mapped.decision.tool_name, SalesToolName.EXPECTED_REVENUE)
        self.assertEqual(mapped.decision.arguments, {"period": "this_month"})
        self.assertEqual(mapped.decision.response_mode, SalesResponseMode.SUMMARY)

    async def test_semantic_project_field_frame_maps_to_project_lookup_before_planner(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="서울시설공단 사업의 담당자는 누구야?",
            thread_id="semantic-project-field",
            planning_context={},
            tools=[],
            understanding=SalesQuestionUnderstanding(
                response_shape=SalesQuestionResponseShape.PROJECT_FIELD_ANSWER,
                project_name_candidate="서울시설공단 사업",
                requested_fields=["owner_name"],
                confidence=0.88,
                reason="특정 사업의 담당자를 묻는 단건 필드 조회 질문",
            ),
        )

        normalized = await runner.normalize_semantic_frame(state)
        mapped = await runner.map_semantic_intent(normalized)

        self.assertEqual(mapped.decision.tool_name, SalesToolName.PROJECT_LOOKUP)
        self.assertEqual(mapped.decision.intent, SalesExecutionIntent.PROJECT_LOOKUP)
        self.assertEqual(mapped.decision.response_mode, SalesResponseMode.DETAIL)
        self.assertEqual(mapped.decision.arguments["project_name"], "서울시설공단 사업")
        self.assertEqual(mapped.decision.arguments["requested_fields"], ["owner_name"])

    async def test_semantic_metric_mapper_does_not_force_unknown_metric(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="이번 달 애매한 금액 알려줘",
            thread_id="semantic-no-map",
            planning_context={},
            tools=[],
            understanding=SalesQuestionUnderstanding(
                response_shape=SalesQuestionResponseShape.DIRECT_METRIC_ANSWER,
                metric=SalesMetricSpec(
                    category="unknown",
                    target="unknown",
                    aggregation="sum",
                    timing="unknown",
                ),
                temporal_scope={"period": "this_month"},
                confidence=0.4,
                reason="지표가 불명확함",
            ),
        )

        normalized = await runner.normalize_semantic_frame(state)
        mapped = await runner.map_semantic_intent(normalized)

        self.assertIsNone(mapped.decision)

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

    async def test_temporal_scope_node_redirects_wrong_project_lookup_to_query(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="3일 내로 입찰 마감인 사업 알려줘",
            thread_id="temporal",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.PROJECT_LOOKUP,
                intent=SalesExecutionIntent.PROJECT_LOOKUP,
                response_mode=SalesResponseMode.DETAIL,
                arguments={
                    "project_name": "3일내로",
                    "requested_fields": ["bid_due_date"],
                },
                confidence=0.7,
                reason="wrong branch",
            ),
        )

        normalized = await runner.parse_temporal_scope(state)

        self.assertEqual(normalized.decision.tool_name, SalesToolName.QUERY)
        self.assertEqual(normalized.decision.intent, SalesExecutionIntent.PROJECT_LIST)
        self.assertEqual(normalized.decision.response_mode, SalesResponseMode.LIST)
        self.assertEqual(normalized.decision.arguments["date_field"], "bid_due_date")
        self.assertEqual(normalized.decision.arguments["within_days"], 3)
        self.assertEqual(normalized.temporal_scope["within_days"], 3)

    async def test_temporal_scope_does_not_override_direct_metric_plan(self):
        runner = SalesGraphRunner(
            llm=None,
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="이번 달 예상 수금액 알려줘",
            thread_id="temporal-metric",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.EXPECTED_REVENUE,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments={"period": "this_month"},
                confidence=0.9,
                reason="semantic metric mapped",
            ),
        )

        normalized = await runner.parse_temporal_scope(state)

        self.assertEqual(normalized.decision.tool_name, SalesToolName.EXPECTED_REVENUE)
        self.assertEqual(normalized.decision.arguments, {"period": "this_month"})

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

    async def test_project_lookup_matched_result_includes_direct_answer(self):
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
            arguments={"project_name": "누리소프트 SI사업", "requested_fields": ["business_amount"]},
            confidence=0.9,
            reason="test",
        )
        state = SalesGraphState(
            user_message="누리소프트 SI사업에서 사업금액은 얼마야?",
            thread_id="lookup-answer",
            planning_context={},
            tools=[],
            decision=decision,
            execution_mode="direct_project_lookup",
            lookup_spec=decision.arguments,
            raw_result={
                "status": "matched",
                "match_type": "exact",
                "query": "누리소프트 SI사업",
                "requested_fields": ["business_amount"],
                "project": {
                    "project_id": "SALES-1",
                    "project_name": "누리소프트 SI사업",
                    "business_amount": 120000000,
                },
                "candidates": [],
            },
        )

        resolved = await runner.resolve_project_lookup_result(state)
        payload = resolved.raw_result["payload"]
        answer = payload["data"]["answer"]

        self.assertEqual(payload["type"], "sales_project_detail")
        self.assertEqual(answer["label"], "사업금액")
        self.assertEqual(answer["value"], 120000000)
        self.assertEqual(answer["formatted_value"], "120,000,000원")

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
