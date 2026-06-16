"""MCP (Model Context Protocol) server implementation"""

from typing import Dict, Any, List
from app.assistant.intent_router import IntentRouter


class MCPServer:
    """MCP server for O365 Agent integration"""
    
    def __init__(self):
        self.intent_router = IntentRouter()
        self.tools = self._register_tools()
    
    def _register_tools(self) -> Dict[str, callable]:
        """Register available MCP tools"""
        return {
            "list_calendar_events": self._list_calendar_events,
            "create_calendar_event": self._create_calendar_event,
            "list_todo_tasks": self._list_todo_tasks,
            "send_email": self._send_email,
        }
    
    def _list_calendar_events(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("calendar", "list_events", params)
    
    def _create_calendar_event(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("calendar", "create_event", params)
    
    def _list_todo_tasks(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("todo", "list_tasks", params)
    
    def _send_email(self, params: Dict[str, Any]) -> Any:
        return self.intent_router.route("mail", "send_mail", params)
    
    def execute_tool(self, tool_name: str, params: Dict[str, Any]) -> Any:
        """Execute a registered tool"""
        if tool_name not in self.tools:
            raise ValueError(f"Unknown tool: {tool_name}")
        
        tool_func = self.tools[tool_name]
        return tool_func(params)
    
    def list_tools(self) -> List[str]:
        """List all available tools"""
        return list(self.tools.keys())
