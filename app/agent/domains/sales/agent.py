import os
import time
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

try:
    from langgraph.checkpoint.memory import InMemorySaver
except ImportError:
    from langgraph.checkpoint.memory import MemorySaver as InMemorySaver

from app.agent.domains.base import ToolCallingDomainAgent
from app.agent.domains.sales.capability_registry import build_sales_capability_context
from app.agent.domains.sales.graph import SalesGraphRunner
from app.agent.domains.sales.prompt import build_sales_prompt
from app.agent.domains.sales.tool_router import SalesToolRouter
from app.agent.tools.sales_tools import get_sales_tools
from app.lists.lists_service import ListsService
from app.sales.sales_schema import SALES_COLUMN_MAPPING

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
        self._query_contexts: dict[str, dict[str, Any]] = {}
        self._clarification_contexts: dict[str, dict[str, Any]] = {}

    def build_prompt(self) -> str:
        return build_sales_prompt()

    def get_agent_tools(self, user_id: str, access_token: str) -> list[object]:
        return get_sales_tools(access_token)

    def get_execution_tools(
        self, user_id: str, access_token: str
    ) -> dict[str, object]:
        tools = self.get_agent_tools(user_id, access_token)
        return {
            getattr(tool, "name", ""): tool
            for tool in tools
            if getattr(tool, "name", None)
        }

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
            list_name = os.getenv("SALES_LIST_NAME", "MS_Lists_20260624_v6")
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
            "capability_registry": build_sales_capability_context(),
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

    def set_clarification_context(self, thread_id: str, context: dict[str, Any]) -> None:
        self._clarification_contexts[thread_id] = dict(context or {})

    async def run(
        self,
        user_id: str,
        user_message: str,
        access_token: str,
        thread_id: str,
    ) -> dict:
        tools = self.get_agent_tools(user_id, access_token)
        try:
            planning_context = self._build_planning_context(
                user_id=user_id,
                access_token=access_token,
                tools=tools,
            )
            planning_context["previous_query_context"] = self._query_contexts.get(
                thread_id
            )
            clarification_context = self._clarification_contexts.pop(thread_id, None)
            if clarification_context:
                planning_context["clarification_context"] = clarification_context
            runner = SalesGraphRunner(
                llm=self.llm,
                tool_router=self.tool_router,
                checkpointer=self.checkpointer,
                prompt=self.build_prompt(),
                domain_name=self.domain_name,
            )
            response = await runner.run(
                user_message=user_message,
                thread_id=thread_id,
                planning_context=planning_context,
                tools=tools,
            )
            if runner.last_query_context is not None:
                self._query_contexts[thread_id] = runner.last_query_context
            return response
        except Exception as error:
            print(f"[{self.domain_name.title()} Graph Error]", error)
            self.checkpointer = InMemorySaver()
            return self._error_response(error)
