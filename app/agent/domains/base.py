import json
import os
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

try:
    from langgraph.checkpoint.memory import InMemorySaver
except ImportError:
    from langgraph.checkpoint.memory import MemorySaver as InMemorySaver

from app.agent.contracts import PendingAction
from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


class ToolCallingDomainAgent:
    domain_name = "domain"
    execution_tool_names: set[str] = set()
    return_tool_payload = True

    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.checkpointer = InMemorySaver()

    def build_prompt(self) -> str:
        raise NotImplementedError

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        raise NotImplementedError

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        raise NotImplementedError

    def _create_agent(self, user_id: str, access_token: str):
        return create_react_agent(
            model=self.llm,
            tools=self.get_agent_tools(user_id, access_token),
            checkpointer=self.checkpointer,
            prompt=self.build_prompt(),
        )

    @staticmethod
    def _extract_structured_payload(messages) -> dict[str, Any] | None:
        for message in reversed(messages):
            if not isinstance(message, ToolMessage) or not message.content:
                continue
            try:
                payload = json.loads(message.content)
            except Exception:
                continue
            if isinstance(payload, dict) and "payload" in payload:
                return payload
        return None

    async def run(
        self,
        user_id: str,
        user_message: str,
        access_token: str,
        thread_id: str,
    ) -> dict:
        agent = self._create_agent(user_id, access_token)
        config = get_langchain_config(
            tags=[f"{self.domain_name}-agent"],
            metadata={
                "component": f"{self.domain_name}-agent",
                "thread_id": thread_id,
            },
        )
        config["configurable"] = {"thread_id": thread_id}

        try:
            result = await agent.ainvoke(
                {"messages": [("user", user_message)]},
                config=config,
            )
        except Exception as error:
            print(f"[{self.domain_name.title()} Agent Error]", error)
            self.checkpointer = InMemorySaver()
            return self._error_response(error)

        structured = self._extract_structured_payload(result["messages"])
        if self.return_tool_payload and structured:
            return structured

        last_message = result["messages"][-1]
        return {
            "success": True,
            "payload": {
                "type": "text",
                "title": None,
                "message": last_message.content or "처리했습니다.",
                "data": {},
            },
            "error": None,
        }

    async def execute_pending_action(
        self,
        user_id: str,
        access_token: str,
        pending_action: PendingAction,
    ) -> dict:
        if pending_action.action not in self.execution_tool_names:
            return self._error_response(
                ValueError(f"Unsupported pending action: {pending_action.action}")
            )

        tool = self.get_execution_tools(user_id, access_token)[pending_action.action]
        try:
            raw_response = await tool.ainvoke(pending_action.arguments)
            if isinstance(raw_response, str):
                return json.loads(raw_response)
            if isinstance(raw_response, dict):
                return raw_response
            raise TypeError(f"Unexpected tool response: {type(raw_response).__name__}")
        except Exception as error:
            print(f"[{self.domain_name.title()} Pending Action Error]", error)
            return self._error_response(error)

    async def execute_clarified_request(
        self,
        user_id: str,
        access_token: str,
        target_tool: str,
        arguments: dict[str, Any],
    ) -> dict:
        tool = next(
            (
                candidate
                for candidate in self.get_agent_tools(user_id, access_token)
                if getattr(candidate, "name", None) == target_tool
            ),
            None,
        )
        if tool is None:
            return self._error_response(
                ValueError(f"Unsupported clarification target tool: {target_tool}")
            )

        try:
            raw_response = await tool.ainvoke(arguments)
            if isinstance(raw_response, str):
                return json.loads(raw_response)
            if isinstance(raw_response, dict):
                return raw_response
            raise TypeError(f"Unexpected tool response: {type(raw_response).__name__}")
        except Exception as error:
            print(f"[{self.domain_name.title()} Clarified Tool Error]", error)
            return self._error_response(error)

    def _error_response(self, error: Exception) -> dict:
        return {
            "success": False,
            "payload": {
                "type": "error",
                "title": f"{self.domain_name.title()} 처리 오류",
                "message": "요청을 처리하는 중 오류가 발생했습니다. 다시 시도해 주세요.",
                "data": {},
            },
            "error": str(error),
        }
