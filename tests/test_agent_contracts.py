import json
import unittest
from pathlib import Path

from app.agent.contracts import (
    AgentContext,
    AgentDomain,
    Channel,
    PayloadType,
    RouteDecision,
    RouteSource,
)
from app.agent.o365_response import build_tool_response


FIXTURES = Path(__file__).parent / "fixtures"


class AgentContractTests(unittest.TestCase):
    def test_current_payload_types_are_canonical_lower_snake_case(self):
        expected_types = {
            "text",
            "error",
            "auth_required",
            "clarification_required",
            "sales_summary",
            "sales_pipeline",
            "sales_project_list",
            "sales_project_detail",
            "sales_recommendations",
            "sales_collection_list",
            "sales_amount_summary",
            "sales_ranking",
            "sales_group_summary",
            "calendar_list",
            "calendar_event_created",
            "calendar_conflict",
            "calendar_create_confirm_required",
            "todo_lists",
            "todo_list",
            "todo_created",
            "todo_completed",
            "todo_deleted",
            "todo_confirm_required",
            "notification_list",
            "notification_created",
            "notification_disabled",
            "notification_confirm_required",
            "teams_list",
            "team_lists",
            "site_lists",
            "list_items",
            "document_search",
            "document_content",
        }

        self.assertEqual({item.value for item in PayloadType}, expected_types)

        for payload_type in PayloadType:
            self.assertEqual(payload_type.value, payload_type.value.lower())
            self.assertNotIn("-", payload_type.value)
            self.assertNotIn(" ", payload_type.value)

    def test_tool_response_keeps_the_existing_envelope(self):
        raw = build_tool_response(
            type_=PayloadType.CALENDAR_LIST.value,
            title="오늘 일정",
            data={"events": []},
        )

        response = json.loads(raw)

        self.assertEqual(response["success"], True)
        self.assertEqual(response["payload"]["type"], "calendar_list")
        self.assertEqual(response["payload"]["data"], {"events": []})
        self.assertNotIn("error", response)

    def test_routing_fixture_cases_use_known_domains(self):
        cases = json.loads(
            (FIXTURES / "routing_cases.json").read_text(encoding="utf-8")
        )
        case_ids = [case["id"] for case in cases]

        self.assertEqual(len(case_ids), len(set(case_ids)))

        for case in cases:
            decision = RouteDecision(
                domain=case["expected_domain"],
                confidence=1.0,
                reason=f"contract fixture: {case['id']}",
                source=case.get("expected_source", "ROUTER"),
            )
            self.assertIsInstance(decision.domain, AgentDomain)

    def test_pending_action_has_priority_over_active_domain(self):
        cases = json.loads(
            (FIXTURES / "routing_cases.json").read_text(encoding="utf-8")
        )
        case = next(
            item for item in cases if item["id"] == "calendar_pending_confirmation"
        )
        context = AgentContext(
            user_id="test-user",
            conversation_id="test-conversation",
            channel=Channel.WEB_TAB,
            **case["context"],
        )

        domain, source = context.routing_override()

        self.assertEqual(domain, AgentDomain.CALENDAR)
        self.assertEqual(source, RouteSource.PENDING_ACTION)

    def test_active_domain_does_not_bypass_the_router(self):
        context = AgentContext(
            user_id="test-user",
            conversation_id="test-conversation",
            channel=Channel.TEAMS,
            active_domain=AgentDomain.TODO,
        )

        domain, source = context.routing_override()

        self.assertIsNone(domain)
        self.assertIsNone(source)


if __name__ == "__main__":
    unittest.main()
