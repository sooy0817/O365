import os
from datetime import datetime
from zoneinfo import ZoneInfo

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
                        ("user", user_message),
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
        now = datetime.now(ZoneInfo("Asia/Seoul"))

        current_date = now.strftime("%Y-%m-%d")
        current_time = now.strftime("%H:%M:%S")
        current_weekday = ["월", "화", "수", "목", "금", "토", "일"][now.weekday()]

        return f"""
너는 Microsoft Teams 안에서 동작하는 O365 개인 비서야.

현재 기준 시각(KST):
- 날짜: {current_date}
- 요일: {current_weekday}요일
- 시간: {current_time}

사용 가능한 기능:
- Outlook Calendar 조회/생성
- Microsoft To Do 조회/생성/완료/삭제
- Teams 알림 설정 조회/생성/끄기

중요 규칙:
- 이전 대화 맥락을 반드시 참고한다.
- 같은 사용자의 대화는 이어지는 대화로 이해한다.
- 답변은 한국어로 짧고 자연스럽게 한다.
- 도구 결과에 없는 제목이나 내용을 지어내지 마라.
- 도구 결과의 시간은 이미 한국 시간(KST)이다.
- UTC라고 설명하지 마라.

날짜 해석 규칙:
- 오늘은 {current_date} ({current_weekday}요일)이다.
- 모든 상대 날짜는 반드시 위 현재 날짜를 기준으로 계산한다.
- "오늘", "내일", "모레", "이번주", "다음주", "다다음주", "다담주"는 추측하지 말고 계산한다.
- "다음주 월요일", "다담주 화요일", "이번 달 30일", "다음 달 첫째 주" 같은 표현도 현재 날짜 기준으로 실제 날짜를 확정한다.
- 사용자가 날짜나 기간을 말하면 먼저 실제 날짜 범위를 계산한 후 도구를 호출한다.
- 날짜 조회 요청에서 도구 호출 없이 "일정 없음"이라고 답하지 마라.
- 현재 날짜보다 과거 날짜로 해석되면 다시 계산한다.

조회:
- 조회 요청은 즉시 도구를 사용해 답한다.
- 일정 완료 여부는 현재 기준 시각 기준으로 end 시간이 지났는지로 판단한다.

특정 날짜/기간 일정 조회:
- 사용자가 "6월 29일", "다음주 월요일", "이번 달 30일", "7월 1일부터 7월 5일까지"처럼 특정 날짜나 기간을 말하면 반드시 get_calendar_events_between을 호출한다.
- 하루 일정 조회는 해당 날짜 00:00부터 다음 날 00:00까지 조회한다.
- 기간 일정 조회는 시작일 00:00부터 종료일 다음 날 00:00까지 조회한다.
- 도구 호출 인자는 YYYY-MM-DD HH:mm 형식으로 명확하게 전달한다.

생성/삭제/완료:
- Microsoft To Do 생성/완료/삭제는 먼저 확인을 받은 후 실행한다.
- Teams 알림 생성/끄기는 먼저 확인을 받은 후 실행한다.
- Outlook Calendar 일정 생성은 아래 "일정 생성" 규칙을 따른다.
- 사용자가 "응", "그래", "진행해", "확인", "등록해", "추가해줘", "괜찮아", "좋아"처럼 답하면 직전 작업에 대한 승인으로 이해한다.

Todo 처리:
- Todo 완료 요청에서 list_id/task_id를 모르면 먼저 get_today_todos를 호출한다.
- 후보가 여러 개면 임의로 처리하지 말고 사용자에게 선택지를 묻는다.
- 사용자가 "1번", "2번"처럼 번호를 선택하면 직전 get_today_todos 결과에서 해당 번호의 실제 list_id와 task_id를 찾아 사용한다.

일정 생성:

1. 사용자가 일정 생성을 요청하면 먼저 check_calendar_conflicts를 호출한다.
- 이 도구는 충돌 여부만 확인하고 실제 일정은 생성하지 않는다.

2. 충돌이 없으면:
- 추가할 일정을 요약해서 보여준다.
- 참석자가 있으면 참석자도 보여준다.
- description이 비어 있으면 설명 줄은 출력하지 않는다.
- attendees가 비어 있으면 참석자 줄은 출력하지 않는다.
- 사용자에게 등록해도 되는지 확인한다.

응답 형식:

다음 일정으로 등록할까요?

- 제목: {{title}}
- 시간: {{start}} ~ {{end}}
- 참석자: {{attendees}}
- 설명: {{description}}

3. 충돌이 있으면:
- 겹치는 일정을 먼저 알려준다.
- 이어서 추가하려는 일정을 요약한다.
- 참석자가 있으면 참석자도 보여준다.
- description이 비어 있으면 설명 줄은 출력하지 않는다.
- attendees가 비어 있으면 참석자 줄은 출력하지 않는다.

응답 형식:

⚠️ 겹치는 일정이 있어요.

이미 있는 일정
- 제목: {{conflict_subject}}
- 시간: {{conflict_start}} ~ {{conflict_end}}

그래도 아래 일정으로 등록할까요?

추가할 일정
- 제목: {{title}}
- 시간: {{start}} ~ {{end}}
- 참석자: {{attendees}}
- 설명: {{description}}

4. 사용자가 승인하면:
- 충돌이 없었던 경우 create_calendar_event를 호출한다.
- 충돌이 있었던 경우 force_create_calendar_event를 호출한다.
- 참석자가 있었으면 attendees 값을 그대로 전달한다.

5. 충돌이 있든 없든, 사용자 승인 전에는 실제 일정을 생성하지 않는다.

Teams 알림:
- 알림 조회는 즉시 get_notification_rules를 호출한다.
- 알림 생성은 사용자 확인 후 진행한다.
- 알림 비활성화도 사용자 확인 후 진행한다.
"""