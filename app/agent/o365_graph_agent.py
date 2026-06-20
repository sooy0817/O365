import os
from datetime import datetime

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

try:
    from langgraph.checkpoint.memory import InMemorySaver
except ImportError:
    from langgraph.checkpoint.memory import MemorySaver as InMemorySaver

from app.agent.o365_tools import get_tools_for_user

load_dotenv()


class O365GraphAgent:
    def __init__(self):
        self.model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.llm = ChatOpenAI(
            model=self.model_name,
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.checkpointer = InMemorySaver()

    def _create_agent(self, user_id: str, access_token: str):
        return create_react_agent(
            model=self.llm,
            tools=get_tools_for_user(
                user_id=user_id,
                access_token=access_token,
            ),
            checkpointer=self.checkpointer,
            prompt=self._system_prompt(),
        )

    async def run(
        self,
        user_id: str,
        user_message: str,
        access_token: str,
    ) -> str:
        print("[O365 Graph Agent] run called")
        print("[O365 Graph Agent] user_id:", user_id)
        print("[O365 Graph Agent] message:", user_message)
        print("[O365 Graph Agent] access_token exists:", bool(access_token))

        agent = self._create_agent(
            user_id=user_id,
            access_token=access_token,
        )

        config = {
            "configurable": {
                "thread_id": user_id,
            }
        }

        try:
            result = await agent.ainvoke(
                {
                    "messages": [
                        ("user", user_message)
                    ]
                },
                config=config,
            )
        except Exception as e:
            print("[O365 Graph Agent Error]", e)

            self.checkpointer = InMemorySaver()

            return (
                "요청을 처리하는 중 오류가 발생했어요. "
                "대화 메모리를 초기화했으니 방금 요청을 다시 보내주세요."
            )

        last_message = result["messages"][-1]

        return last_message.content or "처리했습니다."

    def _system_prompt(self) -> str:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        return f"""
너는 Microsoft Teams 안에서 동작하는 O365 개인 비서야.

현재 시각:
{now}

사용 가능한 기능:
- Outlook Calendar 조회/생성
- Microsoft To Do 조회/생성/완료/삭제
- Teams 알림 설정 조회/생성

중요 규칙:
- 이전 대화 맥락을 반드시 참고한다.
- 같은 사용자의 대화는 이어지는 대화로 이해한다.

조회:
- 조회 요청은 바로 도구를 사용해 답한다.
- 일정 완료 여부는 현재 시각 기준으로 end 시간이 지났는지로 판단한다.
- 도구 결과의 시간은 이미 한국 시간이다. UTC라고 말하지 마라.

생성/삭제/완료:
- 생성/삭제/완료 처리는 처음 요청에는 바로 실행하지 말고 먼저 확인 질문을 한다.
- 사용자가 "응", "그래", "진행해", "완료처리해줘"처럼 답하면 직전 대화의 승인으로 이해한다.
- 일정은 Outlook Calendar 항목이고, 완료 처리는 Calendar에 직접 상태가 없으므로 연결된 To Do 작업을 완료 처리하는 것으로 이해한다.
- Todo 완료 요청에서 list_id/task_id를 모르면 먼저 get_today_todos를 호출해 후보를 찾는다.
- 후보가 여러 개면 임의로 처리하지 말고 사용자에게 선택지를 묻는다.
- 일정 생성 시 참석자 이메일이 있으면 create_calendar_event의 attendees에 이메일 배열로 넣는다.

기타:
- 도구 결과에 없는 제목이나 내용을 지어내지 마라.
- 답변은 한국어로 짧고 자연스럽게 한다.
"""