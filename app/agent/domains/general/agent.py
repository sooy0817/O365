import os
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


GENERAL_PROMPT = """
너는 O365 Assistant의 일반 대화 Agent다.
- 친절하고 간결한 한국어로 답한다.
- Calendar, To Do, Lists, Notification, Document 도구를 실행할 수 있다고 주장하지 않는다.
- 사용자가 O365 기능을 요청하면 구체적으로 다시 요청하도록 안내한다.
""".strip()


class GeneralAgent:
    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )

    async def run(
        self,
        user_id: str,
        user_message: str,
        access_token: str,
        thread_id: str,
    ) -> dict:
        try:
            result = await self.llm.ainvoke(
                [("system", GENERAL_PROMPT), ("user", user_message)],
                config=get_langchain_config(
                    tags=["general-agent"],
                    metadata={"component": "general-agent", "thread_id": thread_id},
                ),
            )
            message = result.content or "무엇을 도와드릴까요?"
            return {
                "success": True,
                "payload": {
                    "type": "text",
                    "title": None,
                    "message": message,
                    "data": {},
                },
                "error": None,
            }
        except Exception as error:
            return {
                "success": False,
                "payload": {
                    "type": "error",
                    "title": "일반 대화 오류",
                    "message": "응답을 생성하지 못했습니다. 다시 시도해 주세요.",
                    "data": {},
                },
                "error": str(error),
            }
