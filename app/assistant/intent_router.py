"""Intent recognition and command routing"""

from typing import Dict, Any, Tuple

from app.calendar.calendar_command_handler import route_calendar_command
from app.todo.todo_router import route_todo_command
from app.mail.mail_router import route_mail_command


class IntentRouter:
    """Routes natural language intents to appropriate service handlers"""

    def __init__(self):
        self.routers = {
            "calendar": route_calendar_command,
            "todo": route_todo_command,
            "mail": route_mail_command,
        }

    def route(self, intent: str, command: str, params: Dict[str, Any]) -> Any:
        if intent not in self.routers:
            raise ValueError(f"Unknown intent: {intent}")

        router = self.routers[intent]
        return router(command, params)

    def parse_intent(self, user_input: str) -> Tuple[str, str, Dict[str, Any]]:
        return ("calendar", "list_events", {})