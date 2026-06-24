import json
import os
import time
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
    SalesPlanStatus,
    SalesToolDecision,
    SalesToolName,
    SalesToolRouter,
)
from app.agent.tools.sales_tools import get_sales_tools
from app.lists.lists_service import ListsService
from app.sales.sales_schema import SALES_COLUMN_MAPPING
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
        self._columns_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def build_prompt(self) -> str:
        return build_sales_prompt()

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        return get_sales_tools(access_token)

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        return {}

    def _get_columns_context(
        self,
        user_id: str,
        access_token: str,
    ) -> dict[str, Any]:
        cached = self._columns_cache.get(user_id)
        now = time.monotonic()
        if cached and now - cached[0] < 300:
            return cached[1]

        try:
            hostname = os.getenv("SALES_HOSTNAME", "iam1004.sharepoint.com")
            site_path = os.getenv("SALES_SITE_PATH", "/sites/AI")
            list_name = os.getenv("SALES_LIST_NAME", "MS_Lists_mockdata")
            result = ListsService(access_token).get_list_columns_by_site_path(
                hostname=hostname,
                site_path=site_path,
                list_name=list_name,
            )
            columns = [
                {
                    "display_name": column.get("display_name"),
                    "internal_name": column.get("name"),
                    "sales_field": SALES_COLUMN_MAPPING.get(column.get("display_name")),
                }
                for column in result.get("columns", [])
                if SALES_COLUMN_MAPPING.get(column.get("display_name"))
            ]
            context = {
                "source": "sharepoint",
                "list_name": result.get("list_name"),
                "available_columns": columns,
            }
        except Exception as error:
            print("[Sales Capability Context Error]", repr(error))
            context = {
                "source": "unavailable",
                "available_columns": [],
                "error": type(error).__name__,
            }

        self._columns_cache[user_id] = (now, context)
        return context

    def _build_planning_context(
        self,
        user_id: str,
        access_token: str,
        tools: list[object],
    ) -> dict[str, Any]:
        return {
            **self._get_columns_context(user_id, access_token),
            "tool_schemas": [
                {
                    "name": getattr(tool, "name", None),
                    "description": getattr(tool, "description", None),
                    "parameters": tool.args_schema.model_json_schema(),
                }
                for tool in tools
                if getattr(tool, "args_schema", None) is not None
            ],
        }

    @staticmethod
    def _clarification_response(
        user_message: str,
        decision: SalesToolDecision,
    ) -> dict:
        return {
            "success": True,
            "payload": {
                "type": "clarification_required",
                "title": "추가 정보가 필요합니다",
                "message": decision.clarification_question,
                "data": {
                    "pending_clarification": {
                        "original_message": user_message,
                        "target_tool": decision.tool_name.value,
                        "base_arguments": decision.arguments,
                        "question": decision.clarification_question,
                        "options": [
                            option.model_dump()
                            for option in decision.clarification_options
                        ],
                        "allow_free_text": decision.allow_free_text,
                    },
                    "missing_information": decision.missing_information,
                    "confidence": decision.confidence,
                },
            },
            "error": None,
        }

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
    def _add_response_lead(
        structured: dict[str, Any],
        decision: SalesToolDecision | None,
    ) -> dict[str, Any]:
        payload = structured.get("payload")
        if not isinstance(payload, dict) or payload.get("type") == "clarification_required":
            return structured
        if payload.get("message"):
            return structured

        lead = decision.response_lead if decision is not None else None
        if not lead:
            title = payload.get("title") or "요청하신 영업 정보"
            lead = f"{title} 결과는 다음과 같습니다."
        payload["message"] = str(lead).strip()
        return structured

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
            planning_context = self._build_planning_context(
                user_id=user_id,
                access_token=access_token,
                tools=tools,
            )
            decision = await self.tool_router.route(user_message, planning_context)
            print(
                "[Sales Tool Router]",
                decision.tool_name.value if decision.tool_name else None,
                decision.confidence,
                decision.reason,
            )
        except Exception as error:
            print("[Sales Tool Router Error]", repr(error))

        if decision is not None and decision.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            return self._clarification_response(user_message, decision)

        if decision is not None and decision.status == SalesPlanStatus.UNSUPPORTED:
            return {
                "success": False,
                "payload": {
                    "type": "text",
                    "title": "현재 처리하기 어려운 요청",
                    "message": decision.reason,
                    "data": {},
                },
                "error": "unsupported_sales_request",
            }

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
            return self._add_response_lead(structured, decision)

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
