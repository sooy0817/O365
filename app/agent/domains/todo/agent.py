from app.agent.domains.base import ToolCallingDomainAgent
from app.agent.domains.todo.prompt import build_todo_prompt
from app.agent.tools.todo_tools import (
    TODO_EXECUTION_TOOL_NAMES,
    create_todo_tools,
    get_todo_tools_for_user,
)


class TodoAgent(ToolCallingDomainAgent):
    domain_name = "todo"
    execution_tool_names = TODO_EXECUTION_TOOL_NAMES

    def build_prompt(self) -> str:
        return build_todo_prompt()

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        return get_todo_tools_for_user(user_id, access_token)

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        return create_todo_tools(user_id, access_token)
