from app.agent.domains.base import ToolCallingDomainAgent
from app.agent.domains.lists.prompt import build_lists_prompt
from app.agent.tools.lists_tools import get_lists_tools


class ListsAgent(ToolCallingDomainAgent):
    domain_name = "lists"

    def build_prompt(self) -> str:
        return build_lists_prompt()

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        return get_lists_tools(access_token)

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        return {}
