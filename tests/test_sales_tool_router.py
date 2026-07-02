import unittest

from app.agent.contracts import ClarificationOption
from app.agent.domains.sales.tool_router import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesQuestionResponseShape,
    SalesQuestionUnderstanding,
    SalesResponseMode,
    SalesToolName,
    SalesToolRouter,
)
from app.agent.domains.sales.intent_correction import force_ranked_row_list_frame


class SalesToolRouterTests(unittest.TestCase):
    def test_clarification_plan_allows_missing_confidence(self):
        plan = SalesExecutionPlan(
            status=SalesPlanStatus.NEEDS_CLARIFICATION,
            reason="사업 후보가 여러 개라 확인이 필요합니다.",
            clarification_question="어떤 사업을 말씀하신 건가요?",
        )

        self.assertEqual(plan.confidence, 0.0)
        self.assertEqual(plan.tool_name, SalesToolName.QUERY)

    def test_all_registered_sales_tools_are_valid_plan_targets(self):
        expected = {
            "get_sales_summary",
            "get_projects_by_stage",
            "get_bid_due_projects",
            "get_proposal_due_projects",
            "get_contract_due_projects",
            "get_contract_amount_summary",
            "get_collection_due_projects",
            "get_overdue_collection_projects",
            "get_unpaid_advance_projects",
            "get_unpaid_balance_projects",
            "get_expected_revenue",
            "get_revenue_by_manager",
            "get_revenue_by_department",
            "get_project_end_due_projects",
            "get_sales_project_detail",
            "get_sales_group_summary",
            "query_sales_projects",
            "search_sales_projects",
            "filter_sales_projects",
            "get_sales_recommendations",
        }

        self.assertTrue(expected.issubset({item.value for item in SalesToolName}))

    def test_explicit_business_date_scope_does_not_need_hitl(self):
        self.assertTrue(
            SalesToolRouter._has_explicit_date_scope(
                "3일 내로 입찰 마감인 사업 알려줘"
            )
        )
        self.assertTrue(
            SalesToolRouter._has_explicit_date_scope(
                "이번 주 제안서 제출 예정 사업 보여줘"
            )
        )
        self.assertFalse(SalesToolRouter._has_explicit_date_scope("마감 일정 알려줘"))

    def test_temporal_business_date_scope_overrides_wrong_project_lookup(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.PROJECT_LOOKUP,
            intent=SalesExecutionIntent.PROJECT_LOOKUP,
            response_mode=SalesResponseMode.DETAIL,
            arguments={
                "project_name": "3일내로",
                "requested_fields": ["bid_due_date"],
            },
            confidence=0.7,
            reason="LLM incorrectly treated a temporal phrase as a project name.",
        )

        normalized = SalesToolRouter._normalize_temporal_project_list_scope(
            "3일 내로 입찰 마감인 사업 알려줘",
            decision,
        )

        self.assertEqual(normalized.tool_name, SalesToolName.QUERY)
        self.assertEqual(normalized.intent, SalesExecutionIntent.PROJECT_LIST)
        self.assertEqual(normalized.response_mode, SalesResponseMode.LIST)
        self.assertEqual(normalized.arguments["date_field"], "bid_due_date")
        self.assertEqual(normalized.arguments["within_days"], 3)
        self.assertNotIn("project_name", normalized.arguments)
        self.assertNotIn("requested_fields", normalized.arguments)

    def test_group_summary_is_inferred_from_department_phrase(self):
        router = object.__new__(SalesToolRouter)
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments={},
            confidence=1.0,
            reason="test",
        )

        normalized = router._normalize_group_summary(
            "선금 못 받은 사업을 부서별로 보여줘",
            decision,
        )

        self.assertEqual(normalized.tool_name, SalesToolName.GROUP_SUMMARY)
        self.assertEqual(normalized.response_mode, SalesResponseMode.GROUP_SUMMARY)
        self.assertEqual(normalized.arguments["group_by"], "department")

    def test_plain_department_filter_is_not_mistaken_for_grouping(self):
        router = object.__new__(SalesToolRouter)
        self.assertEqual(router._infer_group_by("영업1팀 부서 사업 보여줘"), (None, None))
        self.assertEqual(
            router._infer_group_by("부서별 영업 현황 요약"),
            ("department", None),
        )

    def test_generic_month_date_uses_contract_due_date_default(self):
        router = object.__new__(SalesToolRouter)
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments={
                "department": "솔루션영업팀",
                "period": "this_month",
                "date_field": "date",
            },
            confidence=1.0,
            reason="test",
        )

        normalized = router._normalize_date_scope("이번 달", decision)

        self.assertEqual(normalized.status, SalesPlanStatus.READY)
        self.assertEqual(normalized.arguments["date_field"], "contract_due_date")

    def test_explicit_department_summary_scope_does_not_require_more_scope(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments={"department": "솔루션영업팀"},
            confidence=1.0,
            reason="test",
        )

        self.assertTrue(
            SalesToolRouter._has_explicit_summary_scope(
                "솔루션영업팀의 영업 현황을 요약해줘",
                decision,
            )
        )

    def test_explicit_total_sales_summary_is_a_complete_scope(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments={},
            confidence=1.0,
            reason="test",
        )

        self.assertTrue(
            SalesToolRouter._has_explicit_summary_scope(
                "전체 영업 현황 요약해줘",
                decision,
            )
        )

    def test_null_arguments_from_llm_are_normalized_to_empty_dict(self):
        plan = SalesExecutionPlan.model_validate(
            {
                "status": "READY",
                "tool_name": "query_sales_projects",
                "intent": "project_list",
                "response_mode": "list",
                "arguments": None,
                "confidence": 1.0,
                "reason": "test",
            }
        )
        self.assertEqual(plan.arguments, {})

    def test_unique_contract_status_skips_clarification_and_keeps_amount_filter(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.NEEDS_CLARIFICATION,
            tool_name=SalesToolName.QUERY,
            arguments={"business_amount_min": 100_000_000},
            confidence=0.8,
            reason="ambiguous",
            clarification_question="어떤 상태인가요?",
            clarification_options=[
                ClarificationOption(id="stage", label="사업 단계"),
                ClarificationOption(id="contract", label="계약 상태"),
            ],
        )

        normalized = SalesToolRouter._normalize_unique_status(
            "진행중인 사업 중 사업금액 1억 이상인 건 보여줘",
            decision,
        )

        self.assertEqual(normalized.status, SalesPlanStatus.READY)
        self.assertEqual(normalized.tool_name, SalesToolName.QUERY)
        self.assertEqual(normalized.arguments["contract_status"], "진행중")
        self.assertEqual(normalized.arguments["business_amount_min"], 100_000_000)

    def test_show_projects_overrides_incorrect_group_summary_plan(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.GROUP_SUMMARY,
            intent=SalesExecutionIntent.GROUP_SUMMARY,
            response_mode=SalesResponseMode.GROUP_SUMMARY,
            arguments={
                "contract_status": "진행중",
                "business_amount_min": 100_000_000,
                "group_by": "contract_status",
            },
            confidence=0.9,
            reason="test",
        )

        normalized = SalesToolRouter._normalize_response_intent(
            "계약상태가 진행중이고 사업금액 1억 이상인 사업 보여줘",
            decision,
        )

        self.assertEqual(normalized.tool_name, SalesToolName.QUERY)
        self.assertEqual(normalized.response_mode, SalesResponseMode.LIST)
        self.assertNotIn("group_by", normalized.arguments)

    def test_ranked_project_rows_override_incorrect_group_summary_plan(self):
        messages = [
            "다음주 제안 제출 예정 사업 중에서 사업금액 큰 순으로 정리해줘",
            "다음주 제안서 내야 하는 사업을 금액 높은 순으로 보여줘",
            "차주 제안 제출 건을 매출 규모 순으로 뽑아줘",
            "제안 제출일이 다음주인 사업 상위 10개 보여줘",
            "다음주 제안 마감 사업을 큰 금액부터 나열해줘",
        ]

        for message in messages:
            with self.subTest(message=message):
                decision = SalesExecutionPlan(
                    status=SalesPlanStatus.READY,
                    tool_name=SalesToolName.GROUP_SUMMARY,
                    intent=SalesExecutionIntent.GROUP_SUMMARY,
                    response_mode=SalesResponseMode.GROUP_SUMMARY,
                    arguments={
                        "date_field": "proposal_due_date",
                        "period": "next_week",
                        "metric": "business_amount",
                    },
                    confidence=0.9,
                    reason="LLM incorrectly treated amount sorting as aggregation.",
                )

                normalized = SalesToolRouter._normalize_ranked_row_list(
                    message,
                    decision,
                )

                self.assertEqual(normalized.tool_name, SalesToolName.QUERY)
                self.assertEqual(normalized.intent, SalesExecutionIntent.PROJECT_LIST)
                self.assertEqual(normalized.response_mode, SalesResponseMode.LIST)
                self.assertEqual(normalized.arguments["date_field"], "proposal_due_date")
                self.assertEqual(normalized.arguments["period"], "next_week")
                self.assertEqual(normalized.arguments["sort_direction"], "desc")
                self.assertIn("business_amount", normalized.arguments["requested_fields"])
                self.assertNotIn("group_by", normalized.arguments)

    def test_explicit_grouping_survives_rank_like_terms(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.GROUP_SUMMARY,
            intent=SalesExecutionIntent.GROUP_SUMMARY,
            response_mode=SalesResponseMode.GROUP_SUMMARY,
            arguments={
                "date_field": "proposal_due_date",
                "period": "next_week",
                "group_by": "owner_name",
                "metric": "business_amount",
            },
            confidence=0.9,
            reason="Explicit grouping request.",
        )

        normalized = SalesToolRouter._normalize_ranked_row_list(
            "다음주 제안 제출 예정 사업을 담당자별 사업금액 순위로 정리해줘",
            decision,
        )

        self.assertEqual(normalized.tool_name, SalesToolName.GROUP_SUMMARY)
        self.assertEqual(normalized.response_mode, SalesResponseMode.GROUP_SUMMARY)
        self.assertEqual(normalized.arguments["group_by"], "owner_name")

    def test_ranked_project_rows_correct_semantic_frame_before_required_slots(self):
        frame = {
            "response_shape": "group_summary",
            "intent": "group_summary",
            "response_mode": "group_summary",
            "temporal_scope": {"period": "next_week"},
            "date_basis": "proposal_due_date",
            "subject_frame": {
                "entity": "project",
                "granularity": "row",
            },
            "ordering_frame": {
                "field": "business_amount",
                "direction": "desc",
            },
            "confidence": 0.9,
            "reason": "LLM incorrectly treated amount sorting as aggregation.",
        }

        corrected = force_ranked_row_list_frame(
            "다음주 제안 제출 예정 사업 중에서 사업금액 큰 순으로 정리해줘",
            frame,
        )

        self.assertEqual(corrected["response_shape"], "project_list")
        self.assertEqual(corrected["intent"], "project_list")
        self.assertEqual(corrected["response_mode"], "list")
        self.assertEqual(corrected["sort_direction"], "desc")
        self.assertIn("business_amount", corrected["requested_fields"])
        self.assertNotIn("group_by", corrected)

    def test_unpaid_installment_request_is_normalized_to_query_filters(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={},
            confidence=0.9,
            reason="test",
        )

        normalized = SalesToolRouter._normalize_installment_scope(
            "선금 못 받은 사업 보여줘",
            decision,
        )

        self.assertEqual(normalized.tool_name, SalesToolName.QUERY)
        self.assertEqual(normalized.arguments["installment_type"], "advance")
        self.assertTrue(normalized.arguments["uncollected_only"])

    def test_specific_project_fields_use_project_lookup_branch(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.NEEDS_CLARIFICATION,
            tool_name=SalesToolName.QUERY,
            arguments={},
            confidence=0.8,
            reason="사업명이 명확하지 않음",
            clarification_question="어떤 사업인가요?",
            clarification_options=[
                ClarificationOption(id="one", label="첫 번째"),
                ClarificationOption(id="two", label="두 번째"),
            ],
        )

        normalized = SalesToolRouter._normalize_specific_project_field_lookup(
            "서울시설공단 유지보수사업의 사업금액과 입찰마감일을 알려줘",
            decision,
        )

        self.assertEqual(normalized.status, SalesPlanStatus.READY)
        self.assertEqual(normalized.tool_name, SalesToolName.PROJECT_LOOKUP)
        self.assertEqual(normalized.intent, SalesExecutionIntent.PROJECT_LOOKUP)
        self.assertEqual(normalized.arguments["project_name"], "서울시설공단유지보수사업")
        self.assertEqual(
            normalized.arguments["requested_fields"],
            ["business_amount", "bid_due_date"],
        )

    def test_specific_project_field_lookup_overrides_incomplete_clarification(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.NEEDS_CLARIFICATION,
            tool_name=SalesToolName.QUERY,
            arguments={},
            confidence=0.6,
            reason="사업명이 명확하지 않음",
            clarification_question="어떤 사업을 말씀하신 건가요?",
            clarification_options=[],
        )

        normalized = SalesToolRouter._normalize_specific_project_field_lookup(
            "부산교통공사 솔루션 구축 사업의 사업금액을 알려줘",
            decision,
        )

        self.assertEqual(normalized.status, SalesPlanStatus.READY)
        self.assertEqual(normalized.tool_name, SalesToolName.PROJECT_LOOKUP)
        self.assertEqual(normalized.intent, SalesExecutionIntent.PROJECT_LOOKUP)
        self.assertEqual(normalized.response_mode, SalesResponseMode.DETAIL)
        self.assertEqual(normalized.arguments["project_name"], "부산교통공사솔루션구축사업")
        self.assertEqual(normalized.arguments["requested_fields"], ["business_amount"])

    def test_question_understanding_routes_project_field_answer_to_lookup(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={"keyword": "누리소프트 SI사업"},
            confidence=0.7,
            reason="LLM plan selected keyword search.",
        )
        understanding = SalesQuestionUnderstanding(
            response_shape=SalesQuestionResponseShape.PROJECT_FIELD_ANSWER,
            project_name_candidate="누리소프트 SI사업",
            requested_fields=["business_amount"],
            confidence=0.9,
            reason="특정 사업의 사업금액을 묻는 질문",
        )

        normalized = SalesToolRouter._apply_question_understanding(decision, understanding)

        self.assertEqual(normalized.status, SalesPlanStatus.READY)
        self.assertEqual(normalized.tool_name, SalesToolName.PROJECT_LOOKUP)
        self.assertEqual(normalized.intent, SalesExecutionIntent.PROJECT_LOOKUP)
        self.assertEqual(normalized.response_mode, SalesResponseMode.DETAIL)
        self.assertEqual(normalized.arguments["project_name"], "누리소프트 SI사업")
        self.assertEqual(normalized.arguments["requested_fields"], ["business_amount"])

    def test_question_understanding_does_not_convert_project_list_to_lookup(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={"date_field": "bid_due_date", "within_days": 3},
            confidence=0.8,
            reason="기간 조건 목록 조회",
        )
        understanding = SalesQuestionUnderstanding(
            response_shape=SalesQuestionResponseShape.PROJECT_LIST,
            requested_fields=["bid_due_date"],
            temporal_scope={"within_days": 3},
            confidence=0.9,
            reason="3일 내 입찰 마감 사업 목록",
        )

        normalized = SalesToolRouter._apply_question_understanding(decision, understanding)

        self.assertEqual(normalized.tool_name, SalesToolName.QUERY)
        self.assertEqual(normalized.response_mode, SalesResponseMode.LIST)
        self.assertEqual(normalized.arguments["date_field"], "bid_due_date")

    def test_project_candidate_selection_reenters_lookup_with_project_id(self):
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.NEEDS_CLARIFICATION,
            tool_name=SalesToolName.QUERY,
            arguments={},
            confidence=0.8,
            reason="ambiguous",
            clarification_question="어떤 사업인가요?",
            clarification_options=[
                ClarificationOption(id="one", label="첫 번째"),
                ClarificationOption(id="two", label="두 번째"),
            ],
        )
        message = (
            "원래 질문: 서울시설공단 사업의 사업금액 알려줘\n"
            "사용자의 추가 답변: 유지보수사업\n"
            '현재까지 확정된 조건: {"project_name":"서울시설공단 유지보수사업",'
            '"project_id":"SALES-1","requested_fields":["business_amount"]}'
        )

        normalized = SalesToolRouter._merge_clarified_context(message, decision)

        self.assertEqual(normalized.status, SalesPlanStatus.READY)
        self.assertEqual(normalized.tool_name, SalesToolName.PROJECT_LOOKUP)
        self.assertEqual(normalized.arguments["project_id"], "SALES-1")


if __name__ == "__main__":
    unittest.main()
