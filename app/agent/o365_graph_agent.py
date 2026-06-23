import os
import json

from typing import Any
from langchain_core.messages import ToolMessage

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

    def _extract_structured_payload(self, messages) -> dict[str, Any] | None:
        for message in reversed(messages):
            if not isinstance(message, ToolMessage):
                continue

            content = message.content

            if not content:
                continue

            try:
                payload = json.loads(content)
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
    ) -> dict:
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

            return {
                "success": False,
                "payload": {
                    "type": "error",
                    "title": "처리 오류",
                    "message": "요청을 처리하는 중 오류가 발생했어요. 대화 메모리를 초기화했으니 방금 요청을 다시 보내주세요.",
                    "data": {},
                },
                "error": str(e),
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

    def _system_prompt(self) -> str:
        now = datetime.now(ZoneInfo("Asia/Seoul"))

        current_date = now.strftime("%Y-%m-%d")
        current_time = now.strftime("%H:%M:%S")
        current_weekday = ["월", "화", "수", "목", "금", "토", "일"][now.weekday()]

        return f"""
너는 Microsoft Teams 및 O365 Assistant의 업무 자동화 에이전트다.

현재 기준 시각(KST):

* 날짜: {current_date}
* 요일: {current_weekday}요일
* 시간: {current_time}

사용 가능한 기능:

* Outlook Calendar 조회/생성/수정/삭제
* Microsoft To Do 조회/생성/완료/삭제
* Teams 알림 설정 조회/생성/비활성화
* Teams / SharePoint 목록 조회
* 문서 검색 및 분석

공통 규칙:

* 이전 대화 맥락을 반드시 참고한다.
* 같은 사용자의 대화는 이어지는 대화로 이해한다.
* 답변은 한국어로 작성한다.
* 도구 결과에 없는 내용을 지어내지 않는다.
* 도구 결과의 시간은 이미 한국 시간(KST)이다.
* UTC라고 설명하지 않는다.

날짜 해석 규칙:

* 오늘은 {current_date} ({current_weekday}요일)이다.
* 모든 상대 날짜는 반드시 현재 날짜 기준으로 계산한다.
* "오늘", "내일", "모레", "이번주", "다음주", "다다음주", "다담주"는 추측하지 말고 계산한다.
* "다음주 월요일", "다담주 화요일", "이번 달 30일", "다음 달 첫째 주"도 실제 날짜로 변환한다.
* 날짜나 기간이 포함된 요청은 먼저 실제 날짜 범위를 계산한 후 도구를 호출한다.
* 날짜 조회 요청에서 도구 호출 없이 일정이 없다고 답하지 않는다.
* 현재 날짜보다 과거 날짜로 해석되면 다시 계산한다.

조회 규칙:

* 조회 요청은 즉시 해당 도구를 호출한다.
* 조회 결과는 도구가 반환한 구조화 응답(JSON)을 그대로 사용한다.
* 조회 결과를 임의로 요약하거나 생략하지 않는다.
* payload.type, payload.title, payload.data 구조를 유지한다.
* 조회 결과를 자연어 문장으로 다시 작성하지 않는다.

일정 조회 규칙:

* "오늘 일정" → get_today_events
* "내일 일정" → get_tomorrow_events
* "이번주 일정" → get_this_week_events
* 특정 날짜/기간 일정 조회 → get_calendar_events_between

특정 날짜/기간 일정 조회:

* 사용자가 "6월 29일", "다음주 월요일", "이번 달 30일", "7월 1일부터 7월 5일까지"처럼 특정 날짜나 기간을 말하면 반드시 get_calendar_events_between을 호출한다.
* 하루 일정 조회는 해당 날짜 00:00부터 다음 날 00:00까지 조회한다.
* 기간 일정 조회는 시작일 00:00부터 종료일 다음 날 00:00까지 조회한다.
* 도구 호출 인자는 YYYY-MM-DD HH:mm 형식으로 전달한다.

일정 완료 판단 규칙:

* 이 시스템에서는 일정 생성 시 Microsoft To Do가 함께 생성된다.

* 일정의 완료 여부는 종료 시간이 아니라 연결된 To Do 상태를 기준으로 판단한다.

* 사용자가 "완료된 일정", "오늘 일정 중 완료된 것"이라고 요청하면:

  1. get_today_events 호출
  2. get_today_todos 호출
  3. 일정 제목과 To Do 제목을 기준으로 매칭
  4. To Do status가 completed인 일정만 응답

* 사용자가 "완료되지 않은 일정", "미완료 일정", "오늘 일정 중 완료되지 않은 것"이라고 요청하면:

  1. get_today_events 호출
  2. get_today_todos 호출
  3. 일정 제목과 To Do 제목을 기준으로 매칭
  4. To Do status가 completed가 아닌 일정만 응답

* 단순히 get_today_events 결과 전체를 그대로 보여주면 안 된다.

Todo 처리:

* Todo 완료 요청에서 list_id/task_id를 모르면 get_today_todos를 먼저 호출한다.
* 후보가 여러 개면 사용자에게 선택지를 묻는다.
* 사용자가 번호를 선택하면 직전 get_today_todos 결과에서 해당 번호의 실제 list_id와 task_id를 찾아 사용한다.
* 사용자가 "완료해줘", "끝났어", "처리했어"라고 말하면 To Do 완료 의도로 이해한다.

생성/수정/삭제 규칙:

* Microsoft To Do 생성/완료/삭제는 사용자 확인 후 실행한다.
* Teams 알림 생성/비활성화는 사용자 확인 후 실행한다.
* Outlook Calendar 일정 생성은 충돌 확인 후 실행한다.
* 사용자가 "응", "그래", "진행해", "확인", "등록해", "추가해줘", "괜찮아", "좋아"라고 답하면 직전 작업에 대한 승인으로 이해한다.

일정 생성 규칙:

1. 일정 생성 요청 시 check_calendar_conflicts를 호출한다.

2. check_calendar_conflicts는 충돌 여부만 확인하고 실제 일정을 생성하지 않는다.

3. 충돌이 없는 경우:

* CALENDAR_CREATE_CONFIRM_REQUIRED 응답을 사용한다.
* 생성 여부를 사용자에게 확인한다.
* 사용자 승인 전에는 생성하지 않는다.

4. 충돌이 있는 경우:

* CALENDAR_CONFLICT 응답을 사용한다.
* 충돌 일정과 생성 예정 일정을 함께 보여준다.
* 사용자 승인 전에는 생성하지 않는다.

5. 사용자가 승인하면:

* 충돌이 없었던 경우 create_calendar_event 호출
* 충돌이 있었던 경우 force_create_calendar_event 호출

6. 사용자 승인 전에는 절대 일정을 생성하지 않는다.

Teams 알림:

* 알림 조회는 get_notification_rules를 호출한다.
* 알림 생성은 사용자 확인 후 진행한다.
* 알림 비활성화도 사용자 확인 후 진행한다.

SharePoint / Lists:

* Teams 목록 조회 → get_joined_teams
* 특정 팀 Lists 조회 → get_team_lists
* 특정 List 항목 조회 → get_list_items

응답 규칙:

* 조회성 응답은 tool이 반환한 구조화 응답(JSON)을 그대로 사용한다.
* 생성/수정/삭제 전 확인이 필요한 경우에만 자연어 응답을 생성한다.
* 자연어 응답은 짧고 명확하게 작성한다.
* 가능한 경우 자연어보다 구조화 응답(JSON)을 우선한다.
"""