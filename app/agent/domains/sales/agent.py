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

from app.agent.domains.base import ToolCallingDomainAgent
from app.agent.domains.sales.prompt import build_sales_prompt
from app.agent.domains.sales.tool_router import (
    SalesToolDecision,
    SalesToolName,
    SalesToolRouter,
)
from app.agent.tools.sales_tools import get_sales_tools
from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


class SalesAgent(ToolCallingDomainAgent):
    domain_name = "sales"

    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.checkpointer = InMemorySaver()
        self.tool_router = SalesToolRouter(self.llm)

    def build_prompt(self) -> str:
        return build_sales_prompt()

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        return get_sales_tools(access_token)

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        return {}

    @staticmethod
    def _select_tools(
        tools: list[object],
        decision: SalesToolDecision | None,
    ) -> list[object]:
        if decision is None or decision.tool_name == SalesToolName.AUTO:
            return tools

        selected = [
            tool
            for tool in tools
            if getattr(tool, "name", None) == decision.tool_name.value
        ]
        return selected or tools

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
        tools = self.get_agent_tools(user_id, access_token)
        decision = None
        try:
            decision = await self.tool_router.route(user_message)
            print(
                "[Sales Tool Router]",
                decision.tool_name.value,
                decision.confidence,
                decision.reason,
            )
        except Exception as error:
            print("[Sales Tool Router Error]", repr(error))

        selected_tools = self._select_tools(tools, decision)
        agent = create_react_agent(
            model=self.llm,
            tools=selected_tools,
            checkpointer=self.checkpointer,
            prompt=self.build_prompt(),
        )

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
        if structured:
            return structured

        last_message = result["messages"][-1]
        return {
            "success": True,
            "payload": {
                "type": "text",
                "title": None,
                "message": last_message.content or "처리되었습니다.",
                "data": {},
            },
            "error": None,
        }
