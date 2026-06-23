from app.agent.domains.base import ToolCallingDomainAgent
from app.agent.domains.notification.prompt import build_notification_prompt
from app.agent.tools.notification_tools import (
    NOTIFICATION_EXECUTION_TOOL_NAMES,
    create_notification_tools,
    get_notification_tools_for_user,
)


class NotificationAgent(ToolCallingDomainAgent):
    domain_name = "notification"
    execution_tool_names = NOTIFICATION_EXECUTION_TOOL_NAMES

    def build_prompt(self) -> str:
        return build_notification_prompt()

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        return get_notification_tools_for_user(user_id)

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        return create_notification_tools(user_id)
