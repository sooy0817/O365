import unittest

from app.agent.domains.sales.canonical_frame_reducer import (
    build_canonical_sales_frame,
)
from app.agent.domains.sales.execution_plan_builder import (
    build_execution_plan_from_semantic_frame,
    has_executable_amount_summary,
)
from app.agent.domains.sales.sales_semantic_linker import (
    link_canonical_sales_semantics,
)
from app.agent.domains.sales.sales_semantic_policy import (
    amount_metric_for_installment,
    resolve_date_field_binding,
)
from app.agent.domains.sales.sales_semantics import (
    CollectionState,
    DateRole,
    InstallmentType,
    normalize_collection_state,
    normalize_response_shape,
)
from app.agent.domains.sales.graph import EXECUTION_DATE_FIELDS


class SalesSemanticCompilerTests(unittest.TestCase):
    def test_policy_resolves_balance_due_binding(self):
        installment_type, date_role = resolve_date_field_binding("balance_due_date")

        self.assertEqual(installment_type, InstallmentType.BALANCE)
        self.assertEqual(date_role, DateRole.DUE)
        self.assertEqual(
            amount_metric_for_installment(installment_type.value),
            "balance_amount",
        )

    def test_linker_normalizes_due_date_and_unpaid_state(self):
        linked = link_canonical_sales_semantics(
            intent_frame={
                "intent": "clarification",
                "response_shape": "unknown",
                "response_mode": "clarification",
            },
            slot_frame={
                "filters": {},
                "collection_state": "unpaid",
                "date_basis": "balance_due_date",
                "temporal_scope": {},
            },
            date_basis_resolution={"resolved_date_field": "balance_due_date"},
        )

        self.assertEqual(linked.resolved["installment_type"], "balance")
        self.assertEqual(linked.resolved["date_role"], "due")
        self.assertEqual(linked.resolved["collection_state"], "uncollected")
        self.assertIn("balance_collected_date", linked.evidence_fields)

    def test_reducer_builds_summary_frame_from_canonical_semantics(self):
        frame = build_canonical_sales_frame(
            intent_frame={
                "intent": "clarification",
                "response_shape": "unknown",
                "response_mode": "clarification",
                "ambiguities": ["intent"],
            },
            slot_frame={
                "filters": {},
                "collection_state": "overdue",
                "date_basis": "balance_due_date",
                "temporal_scope": {},
            },
            project_reference_frame={},
            temporal_frame={},
            date_basis_resolution={
                "resolved_date_field": "balance_due_date",
                "needs_user_input": False,
            },
            capability_review={},
            planner_critique={},
            relation_hypotheses=[],
            replan_attempts=0,
            planning_context={},
            user_message="오늘 기준으로 잔금 수금일이 지났는데 아직 수금전인 금액",
            today_iso="2026-07-03",
            has_executable_amount_summary=has_executable_amount_summary,
            only_recoverable_ambiguities=lambda values: True,
        )

        self.assertEqual(frame["semantic_slots"]["installment_type"], "balance")
        self.assertTrue(frame["filters"]["uncollected_only"])
        self.assertEqual(frame["metric"], "balance_amount")
        self.assertEqual(frame["aggregation"], "sum")
        self.assertEqual(frame["intent"], "summary")
        self.assertEqual(frame["temporal_scope"]["date_to"], "2026-07-03")

    def test_execution_plan_builder_uses_canonical_shape(self):
        plan = build_execution_plan_from_semantic_frame(
            {
                "intent": "unknown",
                "response_shape": "summary",
                "response_mode": "summary",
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
            },
            execution_date_fields=EXECUTION_DATE_FIELDS,
            mentions_basis_or_metric_gap=lambda values: False,
            is_current_snapshot_summary_amount_metric_frame=lambda frame: True,
        )

        self.assertEqual(plan.intent.value, "summary")
        self.assertEqual(plan.tool_name.value, "get_sales_summary")

    def test_semantic_enums_normalize_alias_values(self):
        self.assertEqual(
            normalize_collection_state("unpaid"),
            CollectionState.UNCOLLECTED,
        )
        self.assertEqual(
            normalize_response_shape(intent="project_list"),
            normalize_response_shape(response_mode="list"),
        )

    def test_reducer_infers_korean_followup_scope_from_previous_context(self):
        frame = build_canonical_sales_frame(
            intent_frame={
                "intent": "unknown",
                "response_shape": "unknown",
                "response_mode": "clarification",
                "ambiguities": ["intent"],
            },
            slot_frame={
                "filters": {},
                "temporal_scope": {},
            },
            project_reference_frame={},
            temporal_frame={},
            date_basis_resolution={"needs_user_input": False},
            capability_review={},
            planner_critique={},
            relation_hypotheses=[],
            replan_attempts=0,
            planning_context={
                "previous_query_context": {
                    "tool_name": "get_sales_summary",
                    "intent": "summary",
                    "response_mode": "summary",
                    "arguments": {
                        "installment_type": "balance",
                        "uncollected_only": True,
                        "date_field": "balance_due_date",
                        "date_to": "2026-07-03",
                    },
                }
            },
            user_message="이거 어떤어떤 사업이 해당되는지 알 수 있어?",
            today_iso="2026-07-03",
            has_executable_amount_summary=has_executable_amount_summary,
            only_recoverable_ambiguities=lambda values: True,
        )

        self.assertTrue(frame["continue_previous_scope"])
        self.assertEqual(frame["intent"], "project_list")


if __name__ == "__main__":
    unittest.main()
