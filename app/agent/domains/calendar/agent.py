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

from app.agent.domains.calendar.prompt import build_calendar_prompt
from app.agent.contracts import PendingAction
from app.agent.tools.calendar_tools import (
    CALENDAR_EXECUTION_TOOL_NAMES,
    create_calendar_tools,
    get_calendar_tools_for_user,
)
from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


class CalendarAgent:
    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.checkpointer = InMemorySaver()

    def _create_agent(self, user_id: str, access_token: str):
        return create_react_agent(
            model=self.llm,
            tools=get_calendar_tools_for_user(
                user_id=user_id,
                access_token=access_token,
            ),
            checkpointer=self.checkpointer,
            prompt=build_calendar_prompt(),
        )

    @staticmethod
    def _extract_structured_payload(messages) -> dict[str, Any] | None:
        for message in reversed(messages):
            if not isinstance(message, ToolMessage):
                continue
            if not message.content:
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
        agent = self._create_agent(
            user_id=user_id,
            access_token=access_token,
        )

        try:
            config = get_langchain_config(
                tags=["calendar-agent"],
                metadata={
                    "component": "calendar-agent",
                    "thread_id": thread_id,
                },
            )
            config["configurable"] = {"thread_id": thread_id}

            result = await agent.ainvoke(
                {"messages": [("user", user_message)]},
                config=config,
            )
        except Exception as error:
            print("[Calendar Agent Error]", error)
            self.checkpointer = InMemorySaver()
            return {
                "success": False,
                "payload": {
                    "type": "error",
                    "title": "일정 처리 오류",
                    "message": "일정 요청을 처리하는 중 오류가 발생했어요. 방금 요청을 다시 보내주세요.",
                    "data": {},
                },
                "error": str(error),
            }

        structured = self._extract_structured_payload(result["messages"])
        if structured:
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
        if pending_action.action not in CALENDAR_EXECUTION_TOOL_NAMES:
            return {
                "success": False,
                "payload": {
                    "type": "error",
                    "title": "승인 작업 오류",
                    "message": "지원하지 않는 일정 승인 작업입니다.",
                    "data": {},
                },
                "error": f"Unsupported pending action: {pending_action.action}",
            }

        tools = create_calendar_tools(
            user_id=user_id,
            access_token=access_token,
        )
        tool = tools[pending_action.action]

        try:
            raw_response = await tool.ainvoke(pending_action.arguments)
            if isinstance(raw_response, str):
                return json.loads(raw_response)
            if isinstance(raw_response, dict):
                return raw_response
            raise TypeError(
                f"Unexpected calendar tool response: {type(raw_response).__name__}"
            )
        except Exception as error:
            print("[Calendar Pending Action Error]", error)
            return {
                "success": False,
                "payload": {
                    "type": "error",
                    "title": "일정 생성 오류",
                    "message": "승인된 일정을 생성하는 중 오류가 발생했습니다. 중복 생성을 방지하기 위해 다시 승인하지 말고 일정을 먼저 확인해 주세요.",
                    "data": {},
                },
                "error": str(error),
            }
