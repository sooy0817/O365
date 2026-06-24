import unittest

from app.agent.domains.sales.tool_router import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
    SalesToolRouter,
)


class SalesToolRouterTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
