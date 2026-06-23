from app.agent.domains.base import ToolCallingDomainAgent
from app.agent.domains.document.prompt import build_document_prompt
from app.agent.tools.document_tools import get_document_tools


class DocumentAgent(ToolCallingDomainAgent):
    domain_name = "document"
    return_tool_payload = False

    def build_prompt(self) -> str:
        return build_document_prompt()

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        return get_document_tools(access_token)

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        return {}
