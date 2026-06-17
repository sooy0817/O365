"""MCP server implementation"""

from typing import Dict, Any, List

from app.assistant.intent_router import IntentRouter


class MCPServer:
    """MCP server for O365 Agent integration"""

    def __init__(self):
        self.intent_router = IntentRouter()
        self.tools = self._register_tools()

    def _register_tools(self) -> Dict[str, callable]:
        return {
            "list_calendar_events": self._list_calendar_events,
            "create_calendar_event": self._create_calendar_event,
            "update_calendar_event": self._update_calendar_event,
            "delete_calendar_event": self._delete_calendar_event,
            "list_todo_tasks": self._list_todo_tasks,
            "send_email": self._send_email,
        }

    def _list_calendar_events(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("calendar", "list_events", params)

    def _create_calendar_event(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("calendar", "create_event", params)

    def _update_calendar_event(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("calendar", "update_event", params)

    def _delete_calendar_event(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("calendar", "delete_event", params)

    def _list_todo_tasks(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("todo", "list_tasks", params)

    def _send_email(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("mail", "send_mail", params)

    def execute_tool(self, tool_name: str, params: Dict[str, Any]) -> Any:
        if tool_name not in self.tools:
            raise ValueError(f"Unknown tool: {tool_name}")

        return self.tools[tool_name](params)

    def list_tools(self) -> List[str]:
        return list(self.tools.keys())