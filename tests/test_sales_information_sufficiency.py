import unittest

from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)
from app.agent.domains.sales.information_sufficiency import (
    RequirementExtractor,
    ResultDescriptorBuilder,
    SufficiencyEvaluator,
)


class SalesInformationSufficiencyTests(unittest.TestCase):
    def test_requirement_extractor_builds_list_requirements_from_structured_scope(self):
        extractor = RequirementExtractor()
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "date_field": "bid_due_date",
                "date_from": "2026-06-01",
                "date_to": "2026-06-30",
            },
            confidence=0.9,
            reason="test",
        )

        spec = extractor.extract(
            decision=decision,
            intent_frame={"intent": "project_list", "response_mode": "list"},
            slot_frame={"requested_fields": [], "metric": None},
            project_reference_frame={},
        )

        self.assertEqual(spec.intent, "project_list")
        self.assertEqual(spec.answer_mode, "list")
        self.assertEqual(
            [item.field for item in spec.requirements],
            ["project_name", "project_id", "bid_due_date"],
        )

    def test_result_descriptor_builder_marks_summary_as_summary_granularity(self):
        builder = ResultDescriptorBuilder()

        descriptor = builder.build(
            structured={
                "success": True,
                "payload": {
                    "type": "sales_summary",
                    "data": {
                        "total_expected_collection_amount": 1000,
                        "total_projects": 3,
                    },
                },
            },
            query_arguments={"date_field": "bid_due_date"},
            tool_name="get_sales_summary",
        )

        self.assertEqual(descriptor.aggregation_level, "summary")
        self.assertTrue(descriptor.fields["expected_collection_amount"].available)
        self.assertEqual(descriptor.time_scope_applied["date_field"], "bid_due_date")

    def test_summary_balance_amount_satisfies_balance_metric_requirement(self):
        extractor = RequirementExtractor()
        builder = ResultDescriptorBuilder()
        evaluator = SufficiencyEvaluator()
        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments={"metric": "balance_amount", "aggregation": "sum"},
            confidence=0.9,
            reason="test",
        )

        requirement_spec = extractor.extract(
            decision=decision,
            intent_frame={"intent": "summary", "response_mode": "summary"},
            slot_frame={"metric": "balance_amount"},
            project_reference_frame={},
        )
        descriptor = builder.build(
            structured={
                "success": True,
                "payload": {
                    "type": "sales_summary",
                    "data": {
                        "total_balance_amount": 110,
                        "total_projects": 2,
                    },
                },
            },
            query_arguments={},
            tool_name="get_sales_summary",
        )

        sufficiency = evaluator.evaluate(
            requirement_spec=requirement_spec,
            result_descriptor=descriptor,
        )

        self.assertEqual(sufficiency.status, "sufficient")
        self.assertTrue(sufficiency.sufficient)

    def test_sufficiency_evaluator_requests_row_retrieval_for_list_answer_on_summary_result(self):
        extractor = RequirementExtractor()
        builder = ResultDescriptorBuilder()
        evaluator = SufficiencyEvaluator()

        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={
                "date_field": "bid_due_date",
                "date_from": "2026-06-01",
                "date_to": "2026-06-30",
            },
            confidence=0.9,
            reason="test",
        )
        requirement_spec = extractor.extract(
            decision=decision,
            intent_frame={"intent": "project_list", "response_mode": "list"},
            slot_frame={},
            project_reference_frame={},
        )
        descriptor = builder.build(
            structured={
                "success": True,
                "payload": {
                    "type": "sales_summary",
                    "data": {
                        "total_expected_collection_amount": 1000,
                        "total_projects": 3,
                    },
                },
            },
            query_arguments={"date_field": "bid_due_date"},
            tool_name="get_sales_summary",
        )

        sufficiency = evaluator.evaluate(
            requirement_spec=requirement_spec,
            result_descriptor=descriptor,
        )

        self.assertEqual(sufficiency.status, "need_retrieval")
        self.assertEqual(sufficiency.recommended_tool, "query_sales_projects")
        self.assertIn("project_name", sufficiency.missing_information)

    def test_sufficiency_evaluator_accepts_row_level_project_list_result(self):
        extractor = RequirementExtractor()
        builder = ResultDescriptorBuilder()
        evaluator = SufficiencyEvaluator()

        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={"date_field": "bid_due_date"},
            confidence=0.9,
            reason="test",
        )
        requirement_spec = extractor.extract(
            decision=decision,
            intent_frame={"intent": "project_list", "response_mode": "list"},
            slot_frame={},
            project_reference_frame={},
        )
        descriptor = builder.build(
            structured={
                "success": True,
                "payload": {
                    "type": "sales_project_list",
                    "data": {
                        "projects": [
                            {
                                "project_name": "A",
                                "project_id": "1",
                                "bid_due_date": "2026-06-10",
                            }
                        ]
                    },
                },
            },
            query_arguments={"date_field": "bid_due_date"},
            tool_name="query_sales_projects",
        )

        sufficiency = evaluator.evaluate(
            requirement_spec=requirement_spec,
            result_descriptor=descriptor,
        )

        self.assertEqual(sufficiency.status, "sufficient")
        self.assertTrue(sufficiency.sufficient)

    def test_sufficiency_evaluator_accepts_zero_row_list_result(self):
        extractor = RequirementExtractor()
        builder = ResultDescriptorBuilder()
        evaluator = SufficiencyEvaluator()

        decision = SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments={"date_field": "bid_due_date"},
            confidence=0.9,
            reason="test",
        )
        requirement_spec = extractor.extract(
            decision=decision,
            intent_frame={"intent": "project_list", "response_mode": "list"},
            slot_frame={},
            project_reference_frame={},
        )
        descriptor = builder.build(
            structured={
                "success": True,
                "payload": {
                    "type": "sales_project_list",
                    "data": {
                        "projects": [],
                        "count": 0,
                    },
                },
            },
            query_arguments={"date_field": "bid_due_date"},
            tool_name="query_sales_projects",
        )

        sufficiency = evaluator.evaluate(
            requirement_spec=requirement_spec,
            result_descriptor=descriptor,
        )

        self.assertEqual(sufficiency.status, "sufficient")
        self.assertTrue(sufficiency.sufficient)


if __name__ == "__main__":
    unittest.main()
