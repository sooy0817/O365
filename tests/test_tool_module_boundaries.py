import ast
import unittest
from pathlib import Path

from app.agent.tools.formatters import (
    format_event,
    format_notification_rule,
    format_todo,
    to_kst,
)


ROOT = Path(__file__).parents[1]
TOOLS_DIR = ROOT / "app" / "agent" / "tools"

EXPECTED_TOOL_ORDER = [
    "get_today_events",
    "get_tomorrow_events",
    "get_this_week_events",
    "check_calendar_conflicts",
    "create_calendar_event",
    "force_create_calendar_event",
    "get_todo_lists",
    "get_today_todos",
    "create_todo",
    "complete_todo",
    "delete_todo",
    "get_notification_rules",
    "create_notification_rule",
    "disable_notification_by_time",
    "disable_notification_by_title",
    "get_joined_teams",
    "get_team_lists",
    "get_list_items",
    "get_calendar_events_between",
]

EXPECTED_CALENDAR_AGENT_TOOLS = [
    "get_today_events",
    "get_tomorrow_events",
    "get_this_week_events",
    "get_calendar_events_between",
    "get_today_events_by_completion_status",
    "check_calendar_conflicts",
    "create_calendar_event",
    "force_create_calendar_event",
]

EXPECTED_DOMAIN_TOOLS = {
    "calendar_tools.py": {
        "get_today_events",
        "get_tomorrow_events",
        "get_this_week_events",
        "get_today_events_by_completion_status",
        "get_calendar_events_between",
        "check_calendar_conflicts",
        "create_calendar_event",
        "force_create_calendar_event",
    },
    "todo_tools.py": {
        "get_todo_lists",
        "get_today_todos",
        "create_todo",
        "complete_todo",
        "delete_todo",
    },
    "notification_tools.py": {
        "get_notification_rules",
        "create_notification_rule",
        "disable_notification_by_time",
        "disable_notification_by_title",
    },
    "lists_tools.py": {
        "get_joined_teams",
        "get_team_lists",
        "get_list_items",
    },
}

EXPECTED_PAYLOAD_TYPES = {
    "calendar_list",
    "calendar_conflict",
    "calendar_event_created",
    "todo_lists",
    "todo_list",
    "todo_created",
    "todo_completed",
    "todo_deleted",
    "notification_list",
    "notification_created",
    "notification_disabled",
    "teams_list",
    "team_lists",
    "list_items",
}

EXPECTED_TOOL_PARAMETERS = {
    "get_today_events": [],
    "get_tomorrow_events": [],
    "get_this_week_events": [],
    "get_today_events_by_completion_status": ["completed"],
    "get_calendar_events_between": ["start", "end"],
    "check_calendar_conflicts": [
        "title", "start", "end", "description", "attendees"
    ],
    "create_calendar_event": [
        "title", "start", "end", "description", "attendees"
    ],
    "force_create_calendar_event": [
        "title", "start", "end", "description", "attendees"
    ],
    "get_todo_lists": [],
    "get_today_todos": [],
    "create_todo": [
        "title", "due_datetime", "description", "reminder_minutes"
    ],
    "complete_todo": ["list_id", "task_id"],
    "delete_todo": ["list_id", "task_id"],
    "get_notification_rules": [],
    "create_notification_rule": [
        "rule_type", "title", "send_time", "days_of_week", "channel"
    ],
    "disable_notification_by_time": ["send_time"],
    "disable_notification_by_title": ["keyword"],
    "get_joined_teams": [],
    "get_team_lists": ["team_name"],
    "get_list_items": ["team_name", "list_name", "top"],
}


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


class ToolModuleBoundaryTests(unittest.TestCase):
    def test_each_domain_owns_the_expected_decorated_tools(self):
        for filename, expected_names in EXPECTED_DOMAIN_TOOLS.items():
            tree = parse(TOOLS_DIR / filename)
            actual_names = {
                node.name
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef)
                and any(
                    isinstance(decorator, ast.Name) and decorator.id == "tool"
                    for decorator in node.decorator_list
                )
            }
            self.assertEqual(actual_names, expected_names, filename)

    def test_compatibility_aggregator_preserves_tool_order(self):
        tree = parse(ROOT / "app" / "agent" / "o365_tools.py")
        function = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "get_tools_for_user"
        )
        return_node = next(
            node for node in function.body if isinstance(node, ast.Return)
        )
        actual_order = [
            item.slice.value
            for item in return_node.value.elts
            if isinstance(item, ast.Subscript)
            and isinstance(item.slice, ast.Constant)
        ]

        self.assertEqual(actual_order, EXPECTED_TOOL_ORDER)

    def test_calendar_agent_receives_only_calendar_tools(self):
        tree = parse(TOOLS_DIR / "calendar_tools.py")
        assignment = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "CALENDAR_AGENT_TOOL_NAMES"
        )
        actual_names = [item.value for item in assignment.value.elts]

        self.assertEqual(actual_names, EXPECTED_CALENDAR_AGENT_TOOLS)

    def test_payload_types_are_preserved(self):
        actual_types = set()

        for filename in EXPECTED_DOMAIN_TOOLS:
            tree = parse(TOOLS_DIR / filename)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if not isinstance(node.func, ast.Name):
                    continue
                if node.func.id != "build_tool_response":
                    continue
                for keyword in node.keywords:
                    if keyword.arg == "type_" and isinstance(keyword.value, ast.Constant):
                        actual_types.add(keyword.value.value)

        self.assertEqual(actual_types, EXPECTED_PAYLOAD_TYPES)

    def test_tool_parameter_names_are_preserved(self):
        actual_parameters = {}

        for filename in EXPECTED_DOMAIN_TOOLS:
            tree = parse(TOOLS_DIR / filename)
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef):
                    continue
                if node.name not in EXPECTED_TOOL_PARAMETERS:
                    continue
                actual_parameters[node.name] = [arg.arg for arg in node.args.args]

        self.assertEqual(actual_parameters, EXPECTED_TOOL_PARAMETERS)

    def test_domain_modules_do_not_import_other_domain_services(self):
        allowed_service_imports = {
            "calendar_tools.py": {"app.calendar"},
            "todo_tools.py": {"app.todo"},
            "notification_tools.py": {"app.notification", "app.db"},
            "lists_tools.py": {"app.lists"},
        }

        for filename, allowed_prefixes in allowed_service_imports.items():
            tree = parse(TOOLS_DIR / filename)
            service_imports = {
                node.module
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("app.")
                and not node.module.startswith("app.agent")
            }
            self.assertTrue(
                all(
                    any(module.startswith(prefix) for prefix in allowed_prefixes)
                    for module in service_imports
                ),
                f"{filename}: {service_imports}",
            )

    def test_shared_formatters_preserve_current_shapes(self):
        event = format_event(
            {
                "id": "event-1",
                "subject": "회의",
                "start": {"dateTime": "2026-06-23T00:00:00", "timeZone": "UTC"},
                "end": {"dateTime": "2026-06-23T01:00:00", "timeZone": "UTC"},
                "location": {"displayName": "회의실"},
                "bodyPreview": "메모",
                "webLink": "https://example.test/event",
            }
        )
        todo = format_todo(
            {
                "id": "todo-1",
                "_list_id": "list-1",
                "_list_name": "Tasks",
                "title": "할 일",
                "status": "notStarted",
                "dueDateTime": {
                    "dateTime": "2026-06-23T00:00:00",
                    "timeZone": "UTC",
                },
                "body": {"content": "설명"},
            }
        )

        self.assertEqual(event["start"], "2026-06-23 09:00")
        self.assertEqual(event["title"], "회의")
        self.assertEqual(todo["list_id"], "list-1")
        self.assertEqual(todo["due"], "2026-06-23 09:00")
        self.assertEqual(to_kst({}), None)

        class Rule:
            id = 1
            rule_type = "DAILY_SUMMARY"
            title = "요약"
            timezone = "Asia/Seoul"
            days_of_week = None
            channel = "TEAMS"
            is_active = True

            class send_time:
                @staticmethod
                def strftime(_format):
                    return "09:00"

        self.assertEqual(format_notification_rule(Rule())["send_time"], "09:00")
        self.assertEqual(format_notification_rule(Rule())["is_default"], False)


if __name__ == "__main__":
    unittest.main()
