import unittest

from app.agent.domains.sales.clarification_answer_resolver import (
    SalesClarificationAnswerResolver,
)
from app.agent.domains.sales.capability_review import SalesCapabilityReview
from app.agent.domains.sales.execution_validator import SalesExecutionValidator
from app.agent.domains.sales.graph import SalesGraphRunner, SalesGraphState
from app.agent.domains.sales.intent_correction import force_ranked_row_list_frame
from app.agent.domains.sales.semantic_intent_planner import (
    SalesMeaningFrame,
    SalesIntentPlan,
    SalesSemanticIntentPlanner,
    canonicalize_sales_intent_plan,
)
from app.agent.domains.sales.schema_linker import SalesSchemaLinker
from app.agent.domains.sales.temporal_interpreter import SalesTemporalInterpreter
from app.agent.domains.sales.requirement_context import build_requirement_context
from app.agent.domains.sales.required_slot_engine import SalesRequiredSlotEngine
from app.agent.domains.sales.sales_slot_extractor import (
    SalesSlotPlan,
    normalize_sales_slot_plan,
)
from app.agent.domains.sales.tool_router import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesMetricSpec,
    SalesPlanStatus,
    SalesQuestionUnderstanding,
    SalesResponseMode,
    SalesToolName,
)


class SalesGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_understand_question_runs_before_planning_and_stores_state(self):
        class FakeRouter:
            async def understand(self, user_message, planning_context):
                return SalesQuestionUnderstanding(
                    field_frame={
                        "project_name_candidate": "누리소프트 SI사업",
                        "fields": ["business_amount"],
                    },
                    operation_frame={"type": "field_lookup"},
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
            understood.understanding.field_frame["project_name_candidate"],
            "누리소프트 SI사업",
        )
        self.assertEqual(understood.understanding.field_frame["fields"], ["business_amount"])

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
                field_frame={
                    "project_name_candidate": "서울시설공단 사업",
                    "fields": ["owner_name"],
                },
                operation_frame={"type": "field_lookup"},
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


    async def test_build_response_message_prefers_llm_generated_copy(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {
                    "response_message": "2026-07-01부터 2026-07-31까지 예상 수금액은 13,017,200,000원입니다. 수금 예정 대상은 65건입니다."
                }

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="?대쾲 ??예상 수금액 알려줘",
            thread_id="response-message-llm",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments={
                    "date_basis": "collection_due",
                    "date_from": "2026-07-01",
                    "date_to": "2026-07-31",
                    "metric": "expected_collection_amount",
                },
                confidence=1.0,
                reason="test",
            ),
            query_spec={
                "arguments": {
                    "date_basis": "collection_due",
                    "date_from": "2026-07-01",
                    "date_to": "2026-07-31",
                    "metric": "expected_collection_amount",
                },
                "filter_keys": ["date_basis", "date_from", "date_to", "metric"],
            },
            aggregated_result={
                "success": True,
                "payload": {
                    "type": "sales_summary",
                    "title": "예상 수금액 요약",
                    "message": "legacy",
                    "data": {
                        "metric_summary": {
                            "value": 13017200000,
                            "count": 65,
                        }
                    },
                },
            },
        )

        built = await runner.build_response_message(state)

        self.assertEqual(
            built.response_message,
            "2026-07-01부터 2026-07-31까지 예상 수금액은 13,017,200,000원입니다. 수금 예정 대상은 65건입니다.",
        )
        self.assertNotIn("collection_due", built.response_message)

    async def test_build_response_message_falls_back_when_llm_message_builder_fails(self):
        class FailingStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                raise RuntimeError("builder failure")

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FailingStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="?대쾲 ??예상 수금액 알려줘",
            thread_id="response-message-fallback",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments={
                    "date_basis": "collection_due",
                    "date_from": "2026-07-01",
                    "date_to": "2026-07-31",
                    "metric": "expected_collection_amount",
                },
                confidence=1.0,
                reason="test",
            ),
            query_spec={
                "arguments": {
                    "date_basis": "collection_due",
                    "date_from": "2026-07-01",
                    "date_to": "2026-07-31",
                    "metric": "expected_collection_amount",
                },
                "filter_keys": ["date_basis", "date_from", "date_to", "metric"],
            },
        )

        built = await runner.build_response_message(state)

        self.assertIsInstance(built.response_message, str)
        self.assertTrue(built.response_message)
        self.assertNotIn("collection_due", built.response_message)

    async def test_validate_execution_plan_preserves_clarification_state(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="최근 계약한 사업 보여줘",
            thread_id="clarification-guard",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.NEEDS_CLARIFICATION,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={"contract_status": "완료"},
                confidence=0.9,
                reason="최근 범위 확인 필요",
                missing_information=["temporal scope or date range to define 'recent'"],
                clarification_question="'최근'을 어떤 날짜 기준으로 정의할까요?",
            ),
            intent_frame={"intent": "clarification", "response_mode": "clarification"},
            capability_review={
                "status": "needs_clarification",
                "missing_information": ["temporal scope or date range to define 'recent'"],
            },
            planner_critique={
                "recommended_action": "clarify",
                "missing_evidence": ["temporal scope or date range to define 'recent'"],
            },
        )

        validated = await runner.validate_execution_plan(state)

        self.assertEqual(validated.decision.status, SalesPlanStatus.NEEDS_CLARIFICATION)
        self.assertEqual(
            validated.decision.clarification_question,
            "'최근'을 어떤 날짜 기준으로 정의할까요?",
        )

    async def test_build_query_spec_sanitizes_meta_arguments_and_adds_display_fields(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="계약 완료 사업 보여줘",
            thread_id="display-fields",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={
                    "contract_status": "완료",
                    "date_field": "contract_date",
                    "date_basis_type": "none",
                    "needs_user_input": False,
                },
                confidence=0.9,
                reason="test",
            ),
        )

        built = await runner.build_query_spec(state)

        self.assertNotIn("date_basis_type", built.query_spec["arguments"])
        self.assertNotIn("needs_user_input", built.query_spec["arguments"])
        self.assertIn("display_fields", built.query_spec)

        self.assertIn("baseline_fields", built.query_spec)
        self.assertIn("recommended_fields", built.query_spec)
        self.assertIn("owner_name", built.query_spec["baseline_fields"])
        self.assertIn("project_name", built.query_spec["display_fields"])
        self.assertIn("contract_date", built.query_spec["display_fields"])
        self.assertIn("contract_status", built.query_spec["display_fields"])
        self.assertIn("highlight_fields", built.query_spec)
        self.assertIn("contract_date", built.query_spec["highlight_fields"])
        self.assertNotIn("owner_name", built.query_spec["highlight_fields"])

    async def test_semantic_intent_planner_retries_rate_limit_once(self):
        class FakeRateLimitError(Exception):
            pass

        class FakeStructuredBuilder:
            def __init__(self):
                self.calls = 0

            async def ainvoke(self, messages, config=None):
                self.calls += 1
                if self.calls == 1:
                    raise FakeRateLimitError("Rate limit reached. Please try again in 1ms.")
                return {
                    "subject_frame": {"entity": "sales"},
                    "operation_frame": {"type": "aggregate"},
                    "aggregation_frame": {"function": "sum", "metric": "overdue_amount"},
                    "confidence": 0.91,
                    "reason": "The user asked for total overdue amount.",
                }

        class FakeLLM:
            def __init__(self):
                self.builder = FakeStructuredBuilder()

            def with_structured_output(self, schema, method="function_calling"):
                return self.builder

        llm = FakeLLM()
        planner = SalesSemanticIntentPlanner(llm)

        planned = await planner.plan("total overdue as of today", {})

        self.assertEqual(llm.builder.calls, 2)
        self.assertEqual(planned.aggregation_frame["metric"], "overdue_amount")

    async def test_replan_with_expansion_continues_on_rate_limit(self):
        class FakeRateLimitError(Exception):
            pass

        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                raise FakeRateLimitError("Rate limit reached. Please try again in 1ms.")

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="total overdue as of today",
            thread_id="replan-rate-limit",
            planning_context={},
            tools=[],
            intent_frame={
                "intent": "summary",
                "response_shape": "summary",
                "response_mode": "summary",
                "confidence": 0.8,
                "reason": "Initial plan is executable.",
                "needs_replan": True,
            },
            planner_critique={
                "recommended_action": "replan_candidate",
                "reasons": ["Resolved date field for collection_due_date is missing."],
            },
        )

        replanned = await runner.replan_with_expansion(state)

        self.assertEqual(replanned.intent_frame["intent"], "summary")
        self.assertFalse(replanned.intent_frame["needs_replan"])
        self.assertTrue(replanned.intent_frame["replan_failed"])
        self.assertEqual(replanned.replan_attempts, 1)
        self.assertEqual(replanned.planner_critique["recommended_action"], "continue")

    async def test_build_query_spec_includes_sort_field_in_display_fields_with_reason(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="다음주 제안 제출 예정 사업 중에서 사업금액 큰 순으로 정리해줘",
            thread_id="sort-display-fields",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={
                    "date_field": "proposal_due_date",
                    "sort_field": "business_amount",
                    "sort_direction": "desc",
                    "period": "next_week",
                },
                confidence=0.9,
                reason="test",
            ),
        )

        built = await runner.build_query_spec(state)

        self.assertIn("business_amount", built.query_spec["highlight_fields"])
        self.assertIn("business_amount", built.query_spec["display_fields"])
        self.assertEqual(
            built.query_spec["field_selection_reasons"]["business_amount"]["source"],
            "sort_field",
        )
        self.assertNotIn(
            "field_selection_reasons",
            built.query_spec["arguments"],
        )

    async def test_build_query_spec_shows_uncollected_installment_evidence_fields(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="show uncollected balance projects",
            thread_id="balance-uncollected-fields",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={
                    "installment_type": "balance",
                    "uncollected_only": True,
                    "date_field": "balance_due_date",
                    "date_to": "2026-07-02",
                },
                confidence=0.9,
                reason="test",
            ),
        )

        built = await runner.build_query_spec(state)

        self.assertIn("balance_due_date", built.query_spec["highlight_fields"])
        self.assertIn("balance_collected_date", built.query_spec["highlight_fields"])
        self.assertIn("balance_amount", built.query_spec["highlight_fields"])
        self.assertIn("balance_collected_date", built.query_spec["display_fields"])

    async def test_build_query_spec_adds_date_bundle_for_date_list_requests(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="최근 계약한 사업 보여줘",
            thread_id="date-bundle",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={
                    "contract_status": "완료",
                    "date_field": "contract_date",
                    "sort_direction": "desc",
                    "top": 5,
                },
                confidence=0.9,
                reason="test",
            ),
        )

        built = await runner.build_query_spec(state)

        for field in (
            "proposal_due_date",
            "contract_due_date",
            "contract_date",
            "start_due_date",
            "project_end_date",
        ):
            self.assertIn(field, built.query_spec["display_fields"])
            if field != "contract_date":
                self.assertIn(field, built.query_spec["recommended_fields"])
        self.assertIn("contract_date", built.query_spec["highlight_fields"])

    async def test_build_query_spec_adds_amount_bundle_for_amount_requests(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="사업 금액이랑 비율 보여줘",
            thread_id="amount-bundle",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={
                    "requested_fields": ["business_amount"],
                },
                confidence=0.9,
                reason="test",
            ),
        )

        built = await runner.build_query_spec(state)

        for field in (
            "business_amount",
            "advance_rate",
            "interim_rate",
            "balance_rate",
        ):
            self.assertIn(field, built.query_spec["display_fields"])
        for field in ("advance_rate", "interim_rate", "balance_rate"):
            self.assertIn(field, built.query_spec["recommended_fields"])

    async def test_apply_clarification_context_merges_confirmed_arguments(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="최근에 계약한 사업 뭐가 있어?",
            thread_id="clarification-context",
            planning_context={
                "clarification_context": {
                    "arguments": {
                        "contract_status": "완료",
                        "date_field": "contract_date",
                        "top": 5,
                        "sort_direction": "desc",
                    }
                }
            },
            tools=[],
            slot_frame={
                "filters": {},
                "temporal_scope": {},
                "requested_fields": [],
            },
        )

        updated = await runner.apply_clarification_context(state)

        self.assertEqual(updated.slot_frame["filters"]["contract_status"], "완료")
        self.assertEqual(updated.slot_frame["date_basis"], "contract_date")
        self.assertEqual(updated.slot_frame["top"], 5)
        self.assertEqual(updated.slot_frame["sort_direction"], "desc")

    def test_overdue_collection_state_preserves_uncollected_filter(self):
        normalized = normalize_sales_slot_plan(
            "collection due date passed but still uncollected amount",
            SalesSlotPlan(
                filters={},
                collection_state="overdue",
                aggregation="sum",
                metric="balance_amount",
            ),
        )

        self.assertTrue(normalized.filters["uncollected_only"])

    async def test_resolve_date_basis_derives_as_of_scope_for_overdue_collection(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="today 기준으로 수금일이 지났는데 아직 수금전인 금액",
            thread_id="overdue-balance-as-of",
            planning_context={},
            tools=[],
            slot_frame={
                "filters": {"uncollected_only": True},
                "collection_state": "overdue",
                "date_basis": "balance_due_date",
                "temporal_scope": {},
                "metric": "balance_amount",
                "aggregation": "sum",
            },
        )

        resolved = await runner.resolve_date_basis(state)

        self.assertEqual(
            resolved.date_basis_resolution["resolved_date_field"],
            "balance_due_date",
        )
        self.assertIn("date_to", resolved.slot_frame["temporal_scope"])
        self.assertNotIn("date_from", resolved.slot_frame["temporal_scope"])
        self.assertEqual(
            resolved.slot_frame["temporal_scope"]["inferred_from_collection_state"],
            "overdue",
        )

        context = build_requirement_context(
            user_message=resolved.user_message,
            intent_frame={"response_shape": "project_list"},
            slot_frame=resolved.slot_frame,
            temporal_scope=resolved.slot_frame["temporal_scope"],
            decision=None,
        )

        self.assertIsNone(SalesRequiredSlotEngine().evaluate(context))

    async def test_clarified_collection_date_basis_keeps_original_overdue_constraints(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="오늘 날짜 기준으로 수금일이 지났는데 아직 수금전인 금액을 알려줘",
            thread_id="clarified-overdue-balance",
            planning_context={
                "clarification_context": {
                    "expected_slot": "date_basis",
                    "answer": "잔금 예정일",
                    "arguments": {"date_field": "balance_due_date"},
                }
            },
            tools=[],
            slot_frame={
                "filters": {"uncollected_only": True},
                "collection_state": "overdue",
                "temporal_scope": {},
                "metric": "balance_amount",
                "aggregation": "sum",
            },
        )

        updated = await runner.apply_clarification_context(state)
        resolved = await runner.resolve_date_basis(updated)

        self.assertTrue(resolved.slot_frame["filters"]["uncollected_only"])
        self.assertEqual(resolved.slot_frame["collection_state"], "overdue")
        self.assertEqual(resolved.slot_frame["date_basis"], "balance_due_date")
        self.assertEqual(resolved.slot_frame["filters"]["installment_type"], "balance")
        self.assertEqual(resolved.slot_frame["metric"], "balance_amount")
        self.assertEqual(resolved.slot_frame["aggregation"], "sum")
        self.assertIn("date_to", resolved.slot_frame["temporal_scope"])

        context = build_requirement_context(
            user_message=resolved.user_message,
            intent_frame={"response_shape": "project_list"},
            slot_frame=resolved.slot_frame,
            temporal_scope=resolved.slot_frame["temporal_scope"],
            decision=None,
        )

        self.assertIsNone(SalesRequiredSlotEngine().evaluate(context))

    def test_unknown_intent_with_complete_amount_slots_maps_to_summary(self):
        plan = SalesGraphRunner._execution_plan_from_semantic_frame(
            {
                "intent": "unknown",
                "response_shape": "unknown",
                "response_mode": "clarification",
                "filters": {
                    "installment_type": "balance",
                    "uncollected_only": True,
                },
                "temporal_scope": {"date_to": "2026-07-03"},
                "date_basis": "balance_due_date",
                "date_basis_resolution": {
                    "resolved_date_field": "balance_due_date",
                    "needs_user_input": False,
                },
                "aggregation": "sum",
                "metric": "balance_amount",
            }
        )

        self.assertIsNotNone(plan)
        self.assertEqual(plan.tool_name, SalesToolName.SUMMARY)
        self.assertEqual(plan.intent, SalesExecutionIntent.SUMMARY)
        self.assertEqual(plan.arguments["metric"], "balance_amount")

    async def test_canonical_semantic_state_prevents_generic_intent_clarification(self):
        runner = SalesGraphRunner.__new__(SalesGraphRunner)

        state = SalesGraphState(
            user_message="오늘 기준 잔금일이 지났는데 아직 수금전인 금액",
            thread_id="canonical-summary-recovery",
            planning_context={},
            tools=[],
            intent_frame={
                "intent": "clarification",
                "response_shape": "unknown",
                "response_mode": "clarification",
                "ambiguities": ["intent"],
            },
            slot_frame={
                "filters": {
                    "installment_type": "balance",
                    "uncollected_only": True,
                },
                "collection_state": "overdue",
                "metric": "balance_amount",
                "aggregation": "sum",
                "date_basis": "balance_due_date",
                "temporal_scope": {"date_to": "2026-07-03"},
            },
            temporal_frame={"needs_clarification": False},
            date_basis_resolution={
                "resolved_date_field": "balance_due_date",
                "needs_user_input": False,
            },
        )

        updated = await runner.build_clarification_if_needed(state)

        self.assertEqual(updated.semantic_frame["intent"], "summary")
        self.assertEqual(updated.semantic_frame["response_mode"], "summary")
        self.assertEqual(updated.semantic_frame["ambiguities"], [])
        self.assertTrue(updated.semantic_frame["semantic_recovered"])

    def test_last_query_context_falls_back_to_summary_decision(self):
        state = SalesGraphState(
            user_message="total overdue balance amount",
            thread_id="summary-context",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments={
                    "installment_type": "balance",
                    "uncollected_only": True,
                    "date_field": "balance_due_date",
                    "date_to": "2026-07-03",
                    "metric": "balance_amount",
                    "aggregation": "sum",
                },
                confidence=0.9,
                reason="test",
            ),
        )

        context = SalesGraphRunner._last_query_context_from_state(state)

        self.assertEqual(context["tool_name"], SalesToolName.SUMMARY.value)
        self.assertEqual(context["intent"], SalesExecutionIntent.SUMMARY.value)
        self.assertEqual(context["arguments"]["date_field"], "balance_due_date")
        self.assertTrue(context["arguments"]["uncollected_only"])

    async def test_followup_canonical_state_promotes_previous_scope_to_project_list(self):
        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        previous_arguments = {
            "installment_type": "balance",
            "uncollected_only": True,
            "date_field": "balance_due_date",
            "date_to": "2026-07-03",
            "metric": "balance_amount",
            "aggregation": "sum",
        }
        state = SalesGraphState(
            user_message="이거 어떤어떤 사업이 해당되는지 알 수 있어?",
            thread_id="followup-project-list",
            planning_context={
                "previous_query_context": {
                    "tool_name": SalesToolName.SUMMARY.value,
                    "intent": SalesExecutionIntent.SUMMARY.value,
                    "response_mode": SalesResponseMode.SUMMARY.value,
                    "arguments": previous_arguments,
                }
            },
            tools=[],
            intent_frame={
                "intent": "unknown",
                "response_shape": "unknown",
                "response_mode": "clarification",
                "ambiguities": ["intent"],
            },
            slot_frame={
                "continue_previous_scope": True,
                "filters": {},
                "temporal_scope": {},
            },
            temporal_frame={"needs_clarification": False},
            date_basis_resolution={"needs_user_input": False},
        )

        updated = await runner.build_clarification_if_needed(state)
        plan = SalesGraphRunner._execution_plan_from_semantic_frame(
            updated.semantic_frame
        )

        self.assertEqual(updated.semantic_frame["intent"], "project_list")
        self.assertEqual(updated.semantic_frame["response_mode"], "list")
        self.assertTrue(updated.semantic_frame["continue_previous_scope"])
        self.assertEqual(plan.tool_name, SalesToolName.QUERY)
        self.assertEqual(plan.intent, SalesExecutionIntent.PROJECT_LIST)
        self.assertTrue(plan.continue_previous_scope)

    async def test_merge_previous_scope_inherits_summary_arguments_for_list_followup(self):
        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        previous_arguments = {
            "installment_type": "balance",
            "uncollected_only": True,
            "date_field": "balance_due_date",
            "date_to": "2026-07-03",
            "metric": "balance_amount",
            "aggregation": "sum",
        }
        state = SalesGraphState(
            user_message="이거 어떤어떤 사업이 해당되는지 알 수 있어?",
            thread_id="followup-merge",
            planning_context={
                "previous_query_context": {
                    "tool_name": SalesToolName.SUMMARY.value,
                    "intent": SalesExecutionIntent.SUMMARY.value,
                    "response_mode": SalesResponseMode.SUMMARY.value,
                    "arguments": previous_arguments,
                }
            },
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={},
                confidence=0.9,
                reason="test",
                continue_previous_scope=True,
            ),
        )

        merged = await runner.merge_previous_scope(state)

        self.assertEqual(
            merged.decision.arguments["date_field"],
            "balance_due_date",
        )
        self.assertTrue(merged.decision.arguments["uncollected_only"])
        self.assertEqual(merged.decision.arguments["installment_type"], "balance")

    async def test_capability_review_fast_paths_followup_previous_scope_project_list(self):
        class FailingCapabilityReviewer:
            async def review(self, **kwargs):
                raise AssertionError("capability reviewer should not be called")

        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        runner.capability_reviewer = FailingCapabilityReviewer()
        previous_arguments = {
            "installment_type": "balance",
            "uncollected_only": True,
            "date_field": "balance_due_date",
            "date_to": "2026-07-03",
            "metric": "balance_amount",
            "aggregation": "sum",
        }
        state = SalesGraphState(
            user_message="이거 어떤어떤 사업이 해당되는지 알 수 있어?",
            thread_id="followup-capability-fast-path",
            planning_context={
                "previous_query_context": {
                    "tool_name": SalesToolName.SUMMARY.value,
                    "intent": SalesExecutionIntent.SUMMARY.value,
                    "response_mode": SalesResponseMode.SUMMARY.value,
                    "arguments": previous_arguments,
                }
            },
            tools=[],
            intent_frame={
                "intent": "unknown",
                "response_shape": "unknown",
                "response_mode": "clarification",
                "ambiguities": ["intent"],
            },
            slot_frame={
                "continue_previous_scope": True,
                "filters": {},
                "temporal_scope": {},
            },
            temporal_frame={"needs_clarification": False},
            date_basis_resolution={"needs_user_input": False},
        )

        reviewed = await runner.review_capability(state)

        self.assertTrue(reviewed.capability_review["fast_path"])
        self.assertEqual(reviewed.capability_review["status"], "single")
        self.assertEqual(reviewed.semantic_state["intent"], "project_list")

    async def test_capability_review_fast_paths_supported_summary_without_llm(self):
        class FailingCapabilityReviewer:
            async def review(self, **kwargs):
                raise AssertionError("capability reviewer should not be called")

        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        runner.capability_reviewer = FailingCapabilityReviewer()

        state = SalesGraphState(
            user_message="total overdue amount",
            thread_id="capability-fast-path",
            planning_context={},
            tools=[],
            intent_frame={
                "intent": "summary",
                "response_shape": "summary",
                "response_mode": "summary",
                "aggregation_frame": {"function": "sum", "metric": "overdue_amount"},
                "confidence": 0.8,
            },
            slot_frame={"metric": "overdue_amount", "temporal_scope": {}},
            date_basis_resolution={"needs_user_input": False},
        )

        reviewed = await runner.review_capability(state)

        self.assertTrue(reviewed.capability_review["fast_path"])
        self.assertEqual(reviewed.capability_review["status"], "single")

    async def test_capability_review_fast_paths_complete_amount_slots_with_unknown_intent(self):
        class FailingCapabilityReviewer:
            async def review(self, **kwargs):
                raise AssertionError("capability reviewer should not be called")

        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        runner.capability_reviewer = FailingCapabilityReviewer()

        state = SalesGraphState(
            user_message="uncollected balance amount",
            thread_id="capability-amount-slots-fast-path",
            planning_context={},
            tools=[],
            intent_frame={
                "intent": "unknown",
                "response_shape": "unknown",
                "response_mode": "clarification",
                "confidence": 0.5,
            },
            slot_frame={
                "filters": {"installment_type": "balance", "uncollected_only": True},
                "metric": "balance_amount",
                "aggregation": "sum",
                "date_basis": "balance_due_date",
                "temporal_scope": {"date_to": "2026-07-03"},
            },
            date_basis_resolution={
                "resolved_date_field": "balance_due_date",
                "needs_user_input": False,
            },
        )

        reviewed = await runner.review_capability(state)

        self.assertTrue(reviewed.capability_review["fast_path"])
        self.assertEqual(reviewed.capability_review["status"], "single")

    async def test_semantic_critique_skips_llm_after_capability_fast_path(self):
        class FailingPlanCritic:
            async def critique(self, **kwargs):
                raise AssertionError("plan critic should not be called")

        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        runner.plan_critic = FailingPlanCritic()

        state = SalesGraphState(
            user_message="total overdue amount",
            thread_id="critique-fast-path",
            planning_context={},
            tools=[],
            intent_frame={
                "intent": "summary",
                "response_shape": "summary",
                "response_mode": "summary",
                "aggregation_frame": {"function": "sum", "metric": "overdue_amount"},
                "confidence": 0.8,
            },
            slot_frame={"metric": "overdue_amount", "temporal_scope": {}},
            temporal_frame={"needs_clarification": False},
            capability_review={"status": "single", "fast_path": True},
            date_basis_resolution={"needs_user_input": False},
        )

        critiqued = await runner.critique_semantic_plan(state)

        self.assertTrue(critiqued.planner_critique["fast_path"])
        self.assertEqual(critiqued.planner_critique["recommended_action"], "continue")
        self.assertFalse(critiqued.intent_frame["needs_replan"])

    def test_intent_understanding_frame_feeds_event_ranking_and_as_of_slots(self):
        slot_frame = SalesGraphRunner._merge_intent_understanding_into_slot_frame(
            intent_frame={
                "event_frame": {
                    "event_type": "contracted",
                    "status_filter": {"contract_status": "완료"},
                    "date_basis": "contract_date",
                },
                "ranking_frame": {
                    "rank_type": "latest",
                    "date_basis": "contract_date",
                    "sort_direction": "desc",
                    "top": 5,
                },
                "temporal_semantics": {
                    "kind": "as_of",
                    "date_to": "2026-07-01",
                    "label": "2026-07-01 기준",
                },
            },
            slot_frame={
                "filters": {},
                "temporal_scope": {},
                "requested_fields": [],
            },
        )

        self.assertEqual(slot_frame["filters"]["contract_status"], "완료")
        self.assertEqual(slot_frame["date_basis"], "contract_date")
        self.assertEqual(slot_frame["top"], 5)
        self.assertEqual(slot_frame["sort_direction"], "desc")
        self.assertEqual(slot_frame["temporal_scope"]["date_to"], "2026-07-01")
        self.assertNotIn("date_from", slot_frame["temporal_scope"])

    def test_amount_ranked_proposal_due_request_overrides_group_summary(self):
        slot_frame = SalesGraphRunner._merge_intent_understanding_into_slot_frame(
            intent_frame={
                "response_shape": "group_summary",
                "intent": "group_summary",
                "response_mode": "group_summary",
                "event_frame": {
                    "event_type": "proposal_due",
                    "date_basis": "proposal_due_date",
                },
                "ranking_frame": {
                    "rank_type": "largest",
                    "date_basis": "proposal_due_date",
                    "sort_direction": "desc",
                },
                "ordering_frame": {
                    "field": "business_amount",
                    "direction": "desc",
                },
                "subject_frame": {
                    "entity": "project",
                    "granularity": "row",
                },
                "temporal_semantics": {"kind": "range", "period": "next_week"},
                "interpretation": "다음주 제안 제출 예정 사업을 사업금액 기준으로 정리",
            },
            slot_frame={
                "filters": {},
                "temporal_scope": {},
                "requested_fields": [],
            },
        )
        frame = {
            "response_shape": "group_summary",
            "intent": "group_summary",
            "response_mode": "group_summary",
            **slot_frame,
        }
        corrected = force_ranked_row_list_frame(
            "다음주 제안 제출 예정 사업 중에서 사업금액 큰 순으로 정리해줘",
            frame,
        )

        self.assertEqual(corrected["intent"], "project_list")
        self.assertEqual(corrected["response_mode"], "list")
        self.assertEqual(corrected["date_basis"], "proposal_due_date")
        self.assertEqual(corrected["temporal_scope"]["period"], "next_week")
        self.assertEqual(corrected["sort_field"], "business_amount")
        self.assertEqual(corrected["sort_direction"], "desc")
        self.assertIn("business_amount", corrected["requested_fields"])

    def test_intent_merge_does_not_infer_sort_field_from_interpretation_text(self):
        slot_frame = SalesGraphRunner._merge_intent_understanding_into_slot_frame(
            intent_frame={
                "event_frame": {
                    "event_type": "proposal_due",
                    "date_basis": "proposal_due_date",
                },
                "ranking_frame": {
                    "rank_type": "largest",
                    "date_basis": "proposal_due_date",
                    "sort_direction": "desc",
                },
                "interpretation": "다음주 제안 제출 예정 사업을 사업금액 기준으로 정리",
            },
            slot_frame={
                "filters": {},
                "temporal_scope": {},
                "requested_fields": [],
            },
        )

        self.assertEqual(slot_frame["date_basis"], "proposal_due_date")
        self.assertEqual(slot_frame["sort_direction"], "desc")
        self.assertNotIn("sort_field", slot_frame)

    def test_intent_plan_canonicalizes_ordering_without_grouping_to_project_list(self):
        plan = SalesIntentPlan(
            response_shape="group_summary",
            intent="group_summary",
            response_mode="group_summary",
            ordering_frame={
                "field": "business_amount",
                "direction": "desc",
            },
            grouping_frame={},
            aggregation_frame={},
            temporal_semantics={"kind": "range"},
            interpretation=(
                "다음주 제안서 제출 예정 사업을 사업금액 큰 순으로 "
                "정리해달라는 요청입니다."
            ),
            ambiguities=[],
            confidence=0.9,
            reason="제안서 제출일 기준으로 사업금액을 정리해달라는 요청입니다.",
        )

        canonical = canonicalize_sales_intent_plan(plan)

        self.assertEqual(canonical.response_shape, "project_list")
        self.assertEqual(canonical.intent, "project_list")
        self.assertEqual(canonical.response_mode, "list")
        self.assertEqual(canonical.subject_frame["entity"], "project")
        self.assertEqual(canonical.subject_frame["granularity"], "row")
        self.assertEqual(canonical.operation_frame["type"], "sort")

    def test_meaning_frame_normalizes_null_frames_from_structured_output(self):
        frame = SalesMeaningFrame.model_validate(
            {
                "subject_frame": {"entity": "project", "granularity": "row"},
                "operation_frame": {"type": "list"},
                "event_frame": {},
                "ordering_frame": None,
                "grouping_frame": None,
                "aggregation_frame": None,
                "ranking_frame": None,
                "temporal_semantics": {},
                "field_frame": None,
                "interpretation": "List overdue collection projects.",
                "ambiguities": [],
                "confidence": 0.8,
                "reason": "The user asked for overdue collection projects.",
            }
        )

        self.assertEqual(frame.ordering_frame, {})
        self.assertEqual(frame.grouping_frame, {})
        self.assertEqual(frame.aggregation_frame, {})
        self.assertEqual(frame.ranking_frame, {})
        self.assertEqual(frame.field_frame, {})

    async def test_apply_clarification_context_clears_period_when_date_bound_is_confirmed(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="오늘 기준",
            thread_id="clarification-current-bound",
            planning_context={
                "clarification_context": {
                    "arguments": {
                        "date_to": "2026-07-01",
                        "period_label": "2026-07-01 기준",
                    }
                }
            },
            tools=[],
            slot_frame={
                "filters": {},
                "temporal_scope": {
                    "period": "this_month",
                    "date_from": "2026-07-01",
                    "date_to": "2026-07-31",
                    "period_label": "이번 달",
                },
                "requested_fields": [],
            },
        )

        updated = await runner.apply_clarification_context(state)

        self.assertNotIn("period", updated.slot_frame["temporal_scope"])
        self.assertEqual(updated.slot_frame["temporal_scope"]["date_from"], "2026-07-01")
        self.assertEqual(updated.slot_frame["temporal_scope"]["date_to"], "2026-07-01")

    async def test_apply_clarification_context_treats_today_ranked_answer_as_upper_bound(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="최근에 계약한 사업 뭐가 있어?",
            thread_id="clarification-as-of-ranked",
            planning_context={
                "clarification_context": {
                    "expected_slot": "list_scope",
                    "answer": "오늘 기준으로 최신 5개",
                    "arguments": {
                        "date_to": "2026-07-01",
                        "period_label": "2026-07-01 기준",
                        "top": 5,
                        "sort_direction": "desc",
                    },
                }
            },
            tools=[],
            slot_frame={
                "filters": {},
                "temporal_scope": {
                    "period": "this_month",
                    "date_from": "2026-07-01",
                    "date_to": "2026-07-31",
                },
                "requested_fields": [],
            },
        )

        updated = await runner.apply_clarification_context(state)

        self.assertNotIn("period", updated.slot_frame["temporal_scope"])
        self.assertNotIn("date_from", updated.slot_frame["temporal_scope"])
        self.assertEqual(updated.slot_frame["temporal_scope"]["date_to"], "2026-07-01")
        self.assertEqual(updated.slot_frame["top"], 5)
        self.assertEqual(updated.slot_frame["sort_direction"], "desc")

    async def test_apply_clarification_context_sets_temporal_hint_from_answer(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="최근에 계약한 사업 뭐가 있어?",
            thread_id="clarification-temporal-hint",
            planning_context={
                "clarification_context": {
                    "expected_slot": "list_scope",
                    "answer": "오늘 기준으로 최신 5개",
                    "arguments": {
                        "date_to": "2026-07-01",
                        "period_label": "2026-07-01 기준",
                    },
                }
            },
            tools=[],
            slot_frame={
                "filters": {},
                "temporal_scope": {},
                "requested_fields": [],
            },
        )

        updated = await runner.apply_clarification_context(state)

        self.assertEqual(updated.slot_frame["temporal_hint"], "오늘 기준으로 최신 5개")

    async def test_interpret_temporal_scope_preserves_clarified_temporal_scope(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"status": "not_provided"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="최근에 계약한 사업 뭐가 있어?",
            thread_id="clarified-temporal-preserve",
            planning_context={
                "clarification_context": {
                    "expected_slot": "list_scope",
                    "answer": "오늘 기준으로 최신 5개",
                }
            },
            tools=[],
            slot_frame={
                "temporal_scope": {
                    "date_to": "2026-07-01",
                    "period_label": "2026-07-01 기준",
                },
                "temporal_hint": "오늘 기준으로 최신 5개",
            },
        )

        updated = await runner.interpret_temporal_scope(state)

        self.assertEqual(updated.slot_frame["temporal_scope"]["date_to"], "2026-07-01")
        self.assertNotIn("date_from", updated.slot_frame["temporal_scope"])

    async def test_temporal_interpreter_resolves_planned_all_time_scope(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {
                    "status": "resolved",
                    "scope_type": "all_time",
                    "raw_expression": "all records",
                    "display_label": "All time",
                    "confidence": 0.95,
                    "reason": "The user asked for the complete list without a date limit.",
                }

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        interpreted = await SalesTemporalInterpreter(FakeLLM()).interpret(
            user_message="show the full list",
            planning_context={},
            temporal_scope={},
            temporal_hint="show the full list",
        )

        self.assertFalse(interpreted["needs_clarification"])
        self.assertTrue(interpreted["temporal_scope"]["all_time"])
        self.assertEqual(interpreted["temporal_scope"]["period_label"], "All time")

    async def test_resolve_clarification_answer_treats_list_scope_current_bound_as_temporal(self):
        resolver = SalesClarificationAnswerResolver(llm=None)

        resolved = await resolver.resolve(
            expected_slot="list_scope",
            user_message="오늘 기준 최신 5개",
            planning_context={},
            base_arguments={},
        )

        self.assertEqual(resolved.get("date_to"), resolved.get("date_to"))
        self.assertIn("date_to", resolved)
        self.assertNotIn("date_from", resolved)

    async def test_resolve_clarification_answer_accepts_planned_all_time_scope(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {
                    "status": "resolved",
                    "scope_type": "all_time",
                    "raw_expression": "show all",
                    "display_label": "All time",
                    "confidence": 0.95,
                    "reason": "The user selected the full available period.",
                }

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        resolver = SalesClarificationAnswerResolver(llm=FakeLLM())

        resolved = await resolver.resolve(
            expected_slot="list_scope",
            user_message="show all",
            planning_context={},
            base_arguments={"date_basis": "advance_due_date"},
        )

        self.assertTrue(resolved["all_time"])
        self.assertEqual(resolved["period_label"], "All time")

    async def test_resolve_clarification_answer_accepts_all_time_without_llm(self):
        resolver = SalesClarificationAnswerResolver(llm=None)

        resolved = await resolver.resolve(
            expected_slot="temporal",
            user_message="\uc804\uccb4",
            planning_context={},
            base_arguments={"metric": "business_amount"},
        )

        self.assertTrue(resolved["all_time"])
        self.assertEqual(resolved["period_label"], "\uc804\uccb4 \uae30\uac04")

    def test_clarification_response_infers_temporal_expected_slot(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.NEEDS_CLARIFICATION,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={"metric": "business_amount"},
            clarification_question="Which period?",
            missing_information=["temporal scope or date basis"],
        )

        response = SalesGraphRunner._clarification_response("question", decision)

        pending = response["payload"]["data"]["pending_clarification"]
        self.assertEqual(pending["expected_slot"], "temporal")

    def test_schema_linker_keeps_candidates_as_evidence(self):
        linked = SalesSchemaLinker().link("\uc9c0\uae08 \ucd1d \uc794\uae08\uc561\uc774 \uc5bc\ub9c8\uc57c?")

        self.assertEqual(linked["primary"]["field"], "balance_amount")
        self.assertEqual(linked["primary"]["binding"], "evidence_only")

    def test_schema_linking_reconciles_conflicting_amount_metric(self):
        reconciled = SalesGraphRunner._reconcile_schema_linking(
            {
                "response_shape": "summary",
                "intent": "summary",
                "response_mode": "summary",
                "aggregation_frame": {"function": "sum", "metric": "business_amount"},
            },
            SalesSchemaLinker().link("\uc9c0\uae08 \ucd1d \uc794\uae08\uc561\uc774 \uc5bc\ub9c8\uc57c?"),
        )

        self.assertEqual(reconciled["aggregation_frame"]["metric"], "balance_amount")
        self.assertEqual(reconciled["aggregation_frame"]["original_metric"], "business_amount")

    def test_schema_linking_promotes_total_amount_field_to_summary(self):
        canonical = canonicalize_sales_intent_plan(
            {
                "subject_frame": {"entity": "project", "granularity": "row"},
                "operation_frame": {"type": "list"},
                "field_frame": {
                    "project_name_candidate": None,
                    "fields": ["balance_amount"],
                },
                "confidence": 0.0,
                "reason": "The user asks for total balance amount.",
            }
        ).model_dump()

        reconciled = SalesGraphRunner._reconcile_schema_linking(
            canonical,
            SalesSchemaLinker().link("\uc9c0\uae08 \ucd1d \uc794\uae08\uc561\uc774 \uc5bc\ub9c8\ub098 \ub418\ub294\uc9c0 \uc54c\ub824\uc918"),
        )

        self.assertEqual(reconciled["response_shape"], "summary")
        self.assertEqual(reconciled["aggregation_frame"]["metric"], "balance_amount")
        self.assertEqual(reconciled["aggregation_frame"]["function"], "sum")
        self.assertTrue(reconciled["aggregation_frame"]["schema_promoted"])

    def test_all_time_summary_metric_does_not_need_date_basis_clarification(self):
        state = SalesGraphState(
            user_message="\uc9c0\uae08 \ucd1d \uc794\uae08\uc561\uc774 \uc5bc\ub9c8\ub098 \ub418\ub294\uc9c0 \uc54c\ub824\uc918",
            thread_id="all-time-balance",
            planning_context={},
            tools=[],
            intent_frame={"intent": "summary"},
            slot_frame={
                "metric": "balance_amount",
                "temporal_scope": {"all_time": True, "period_label": "\uc804\uccb4 \uae30\uac04"},
            },
        )

        self.assertTrue(SalesGraphRunner._is_all_time_summary_metric(state))
        self.assertTrue(
            SalesGraphRunner._mentions_date_basis_gap(
                ["date basis for the balance amount calculation"]
            )
        )

    async def test_capability_review_keeps_supported_balance_due_project_list_executable(self):
        class FakeCapabilityReviewer:
            async def review(self, **kwargs):
                return SalesCapabilityReview(
                    status="unsupported",
                    strategy="unsupported",
                    confidence=0.82,
                    reason=(
                        "The request cannot be handled because there is no specific "
                        "tool available to query projects based on balance due date directly."
                    ),
                )

        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        runner.capability_reviewer = FakeCapabilityReviewer()

        state = SalesGraphState(
            user_message="잔금예정일이 오늘 전이고 수금상태가 연체인 사업 목록 보여줘",
            thread_id="balance-due-overdue",
            planning_context={},
            tools=[],
            intent_frame={
                "intent": "project_list",
                "response_mode": "list",
                "date_basis": "balance_due_date",
                "filters": {"collection_status": "연체"},
            },
            slot_frame={
                "filters": {"collection_status": "연체"},
                "temporal_scope": {
                    "date_from": "2026-01-01",
                    "date_to": "2026-07-01",
                },
                "date_basis": "balance_due_date",
            },
            date_basis_resolution={
                "resolution_mode": "direct_column",
                "resolved_date_field": "balance_due_date",
                "needs_user_input": False,
            },
            temporal_frame={
                "temporal_scope": {
                    "date_from": "2026-01-01",
                    "date_to": "2026-07-01",
                }
            },
        )

        reviewed = await runner.review_capability(state)

        self.assertEqual(reviewed.capability_review["status"], "single")
        self.assertEqual(reviewed.capability_review["strategy"], "standard_execution")

    def test_required_slot_engine_treats_recent_project_list_as_missing_scope(self):
        engine = SalesRequiredSlotEngine()
        context = build_requirement_context(
            user_message="최근에 계약한 사업 뭐가 있어? 최신순으로 5개만",
            intent_frame={"response_shape": "project_list"},
            slot_frame={
                "filters": {"contract_status": "완료"},
                "temporal_scope": {},
                "requested_fields": [],
                "top": 5,
                "sort_direction": "desc",
                "date_basis": "contract_date",
            },
            temporal_scope={},
            decision=None,
        )

        result = engine.evaluate(context)

        self.assertIsNotNone(result)
        self.assertEqual(result.primary_slot, "list_scope")

    def test_required_slot_engine_accepts_all_time_as_list_scope(self):
        engine = SalesRequiredSlotEngine()
        context = build_requirement_context(
            user_message="show recent projects",
            intent_frame={"response_shape": "project_list"},
            slot_frame={
                "filters": {"contract_status": "done"},
                "temporal_scope": {"all_time": True, "period_label": "All time"},
                "requested_fields": [],
                "top": 5,
                "sort_direction": "desc",
                "date_basis": "contract_date",
            },
            temporal_scope={"all_time": True, "period_label": "All time"},
            decision=None,
        )

        result = engine.evaluate(context)

        self.assertIsNone(result)

    def test_required_slot_engine_accepts_collection_state_as_list_scope(self):
        engine = SalesRequiredSlotEngine()
        context = build_requirement_context(
            user_message="현재 수금 연체 사업들 보여줘",
            intent_frame={"response_shape": "project_list"},
            slot_frame={
                "filters": {},
                "temporal_scope": {},
                "requested_fields": [],
                "collection_state": "overdue",
            },
            temporal_scope={},
            decision=None,
        )

        result = engine.evaluate(context)

        self.assertIsNone(result)

    def test_execution_validator_clarifies_recent_without_temporal_scope(self):
        validator = SalesExecutionValidator()
        plan = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "date_field": "contract_date",
                "sort_direction": "desc",
                "top": 5,
            },
            confidence=0.9,
            reason="test",
        )

        validated = validator.validate(
            plan,
            user_message="최근에 계약한 사업 뭐가 있어? 최신순으로 5개만",
        )

        self.assertEqual(validated.status, SalesPlanStatus.NEEDS_CLARIFICATION)
        self.assertIn("temporal scope", " ".join(validated.missing_information))

    def test_execution_validator_keeps_ready_for_all_time_latest_query(self):
        validator = SalesExecutionValidator()
        plan = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "all_time": True,
                "period_label": "All time",
                "date_field": "contract_date",
                "sort_direction": "desc",
                "top": 5,
            },
            confidence=0.9,
            reason="test",
        )

        validated = validator.validate(
            plan,
            user_message="show recent projects",
        )

        self.assertEqual(validated.status, SalesPlanStatus.READY)
        self.assertTrue(validated.arguments["all_time"])
        self.assertNotIn("date_from", validated.arguments)
        self.assertNotIn("date_to", validated.arguments)

    def test_query_argument_sanitizer_drops_all_time_before_tool_call(self):
        sanitized = SalesGraphRunner._sanitize_tool_arguments(
            SalesToolName.QUERY,
            {
                "all_time": True,
                "period_label": "All time",
                "date_field": "advance_due_date",
                "installment_type": "advance",
                "uncollected_only": True,
            },
        )

        self.assertNotIn("all_time", sanitized)
        self.assertNotIn("period_label", sanitized)
        self.assertEqual(sanitized["date_field"], "advance_due_date")

    def test_execution_validator_keeps_ready_for_today_bound_latest_query(self):
        validator = SalesExecutionValidator()
        plan = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "date_field": "contract_date",
                "date_to": "2026-07-01",
                "sort_direction": "desc",
                "top": 5,
            },
            confidence=0.9,
            reason="test",
        )

        validated = validator.validate(
            plan,
            user_message="오늘 기준 최신 5개",
        )

        self.assertEqual(validated.status, SalesPlanStatus.READY)
        self.assertEqual(validated.arguments["date_field"], "contract_date")

    async def test_finalize_response_replaces_legacy_payload_message(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"response_message": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="이번달 예상 수금액 알려줘",
            thread_id="finalize-response-message",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments={},
                confidence=1.0,
                reason="test",
            ),
            response_message="이번달 예상 수금액을 정리했습니다.",
            aggregated_result={
                "success": True,
                "payload": {
                    "type": "sales_summary",
                    "title": "summary",
                    "message": "legacy message",
                    "data": {},
                },
                "error": None,
            },
            query_spec={"arguments": {}},
        )

        final = await runner.finalize_response(state)

        self.assertEqual(
            final["payload"]["message"],
            "이번달 예상 수금액을 정리했습니다.",
        )

    def test_minimal_fallback_message_returns_generic_summary_copy(self):
        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        state = SalesGraphState(
            user_message="이번달 예상 수금액 알려줘",
            thread_id="minimal-fallback",
            planning_context={},
            tools=[],
            aggregated_result={
                "success": True,
                "payload": {
                    "type": "sales_summary",
                    "data": {},
                },
            },
        )

        message = runner._minimal_fallback_message(state)

        self.assertEqual(message, "집계 결과를 정리했습니다.")

    async def test_apply_information_sufficiency_retries_with_row_level_tool(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "unused"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="6월 입찰 마감 사업 보여줘",
            thread_id="sufficiency-retry",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments={
                    "date_field": "bid_due_date",
                    "date_from": "2026-06-01",
                    "date_to": "2026-06-30",
                },
                confidence=0.8,
                reason="test",
            ),
            sufficiency_decision={
                "status": "need_retrieval",
                "sufficient": False,
                "recoverable_by_retrieval": True,
                "recommended_tool": "query_sales_projects",
                "missing_information": ["project_name", "bid_due_date"],
                "reason": "Row-level data is required.",
            },
        )

        updated = await runner.apply_information_sufficiency_decision(state)

        self.assertEqual(updated.decision.tool_name, SalesToolName.QUERY)
        self.assertEqual(updated.decision.intent, SalesExecutionIntent.PROJECT_LIST)
        self.assertEqual(updated.decision.response_mode, SalesResponseMode.LIST)
        self.assertEqual(updated.sufficiency_retrieval_attempts, 1)
        self.assertEqual(
            updated.sufficiency_decision["applied_action"],
            "retry_retrieval",
        )
        self.assertEqual(
            runner._route_information_sufficiency(updated),
            "retry_retrieval",
        )

    async def test_apply_information_sufficiency_falls_back_to_hitl_after_retry(self):
        class FakeStructuredBuilder:
            async def ainvoke(self, messages, config=None):
                return {"clarification_question": "어떤 기준으로 다시 좁혀서 볼까요?"}

        class FakeLLM:
            def with_structured_output(self, schema, method="function_calling"):
                return FakeStructuredBuilder()

        runner = SalesGraphRunner(
            llm=FakeLLM(),
            tool_router=None,
            checkpointer=None,
            prompt="",
        )
        state = SalesGraphState(
            user_message="관련 사업 보여줘",
            thread_id="sufficiency-hitl",
            planning_context={},
            tools=[],
            decision=SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={"date_field": "bid_due_date"},
                confidence=0.8,
                reason="test",
            ),
            sufficiency_retrieval_attempts=1,
            sufficiency_decision={
                "status": "need_retrieval",
                "sufficient": False,
                "recoverable_by_retrieval": True,
                "recommended_tool": "query_sales_projects",
                "missing_information": ["topic_anchor"],
                "reason": "The current scope is still too broad.",
            },
        )

        updated = await runner.apply_information_sufficiency_decision(state)

        self.assertEqual(updated.decision.status, SalesPlanStatus.NEEDS_CLARIFICATION)
        self.assertEqual(
            updated.decision.clarification_question,
            "어떤 기준으로 다시 좁혀서 볼까요?",
        )
        self.assertEqual(
            updated.sufficiency_decision["applied_action"],
            "clarification",
        )
        self.assertEqual(
            runner._route_information_sufficiency(updated),
            "clarification",
        )

    async def test_validate_project_reference_skips_keyword_for_structured_date_list_phrase(self):
        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "date_from": "2026-06-01",
                "date_to": "2026-06-30",
                "date_basis": "bid_due_date",
                "date_field": "bid_due_date",
            },
            confidence=0.9,
            reason="test",
        )
        state = SalesGraphState(
            user_message="2026년 6월 1일부터 6월 30일 사이에 입찰 마감이었던 사업 보여줘",
            thread_id="project-reference-generic-date-list",
            planning_context={},
            tools=[],
            decision=decision,
            project_reference_frame={
                "reference_mode": "related_projects",
                "raw_project_phrase": "입찰 마감이었던 사업",
                "reason": "generic phrase misread as related projects",
                "confidence": 0.61,
            },
        )

        validated = await runner.validate_project_reference(state)

        self.assertEqual(validated.decision.arguments["date_field"], "bid_due_date")
        self.assertEqual(validated.decision.arguments["date_basis"], "bid_due_date")
        self.assertNotIn("keyword", validated.decision.arguments)
    async def test_validate_project_reference_does_not_infer_topic_anchor_for_related_projects(self):
        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "date_field": "bid_due_date",
                "period": "this_week",
                "date_basis": "bid_due_date",
            },
            confidence=0.9,
            reason="test",
        )
        state = SalesGraphState(
            user_message="???? ?? ?? ??? ?? ??? ????? ?? ???",
            thread_id="project-reference-topic-anchor",
            planning_context={},
            tools=[],
            decision=decision,
            project_reference_frame={
                "reference_mode": "related_projects",
                "raw_project_phrase": "???? ?? ?? ??? ?? ??? ????? ??",
                "anchor_terms": ["????"],
                "reason": "topic plus structured date condition",
                "confidence": 0.72,
            },
        )

        validated = await runner.validate_project_reference(state)

        self.assertNotIn("keyword", validated.decision.arguments)
        self.assertEqual(validated.decision.arguments["date_field"], "bid_due_date")
        self.assertEqual(validated.decision.arguments["date_basis"], "bid_due_date")

    async def test_validate_project_reference_keeps_planner_keyword_without_local_inference(self):
        runner = SalesGraphRunner.__new__(SalesGraphRunner)
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "keyword": "????",
                "date_field": "bid_due_date",
                "period": "this_week",
                "date_basis": "bid_due_date",
            },
            confidence=0.9,
            reason="test",
        )
        state = SalesGraphState(
            user_message="???? ?? ?? ??? ?? ??? ????? ?? ???",
            thread_id="project-reference-planner-keyword",
            planning_context={},
            tools=[],
            decision=decision,
            project_reference_frame={
                "reference_mode": "related_projects",
                "raw_project_phrase": "???? ?? ?? ??? ?? ??? ????? ??",
                "anchor_terms": ["????"],
                "reason": "planner already resolved topic anchor",
                "confidence": 0.72,
            },
        )

        validated = await runner.validate_project_reference(state)

        self.assertEqual(validated.decision.arguments["keyword"], "????")
        self.assertEqual(validated.decision.arguments["date_field"], "bid_due_date")
        self.assertEqual(validated.decision.arguments["date_basis"], "bid_due_date")

if __name__ == "__main__":
    unittest.main()
