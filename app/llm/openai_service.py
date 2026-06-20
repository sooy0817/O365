import os
import json
from datetime import datetime

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


class OpenAIService:
    def parse_teams_command(self, text: str, now: datetime) -> dict:
        prompt = f"""
너는 Microsoft Teams 안에서 동작하는 O365 일정/할일 비서야.
사용자 메시지를 분석해서 JSON만 반환해.

현재 시각:
{now.strftime("%Y-%m-%d %H:%M:%S")}

지원 intent:
- CREATE_CALENDAR_EVENT
- LIST_TODAY_EVENTS
- LIST_TOMORROW_EVENTS
- LIST_TODO_TODAY
- CREATE_TODO
- UPDATE_NOTIFICATION_RULE
- UNKNOWN

규칙:
- 일정 생성/수정/삭제는 needs_confirmation=true
- 날짜가 없으면 오늘로 추정
- 시간이 없으면 UNKNOWN
- 종료 시간이 없으면 시작 + 1시간
- 참석자가 없으면 attendees=[]
- JSON 외 텍스트 금지

반환 형식:
{{
  "intent": "CREATE_CALENDAR_EVENT",
  "confidence": 0.0,
  "needs_confirmation": true,
  "title": null,
  "start": null,
  "end": null,
  "description": "",
  "attendees": [],
  "reply": "사용자에게 보여줄 짧은 응답"
}}

사용자 메시지:
{text}
"""

        return self._json_call(prompt)

    def resolve_pending_action(
        self,
        pending_action: dict,
        user_message: str,
        now: datetime,
    ) -> dict:
        prompt = f"""
너는 Microsoft Teams 안에서 동작하는 O365 일정/할일 비서야.

현재 사용자는 이전에 제안된 작업에 대해 후속 답변을 하고 있다.
사용자의 답변을 보고 다음 중 하나로 판단해라.

followup_action:
- APPROVE: 사용자가 기존 작업을 승인함
- CANCEL: 사용자가 기존 작업을 취소함
- MODIFY: 사용자가 기존 작업의 일부를 수정함
- ASK_CLARIFICATION: 정보가 부족해서 추가 질문 필요

현재 시각:
{now.strftime("%Y-%m-%d %H:%M:%S")}

이전 pending_action:
{json.dumps(pending_action, ensure_ascii=False)}

사용자 후속 메시지:
{user_message}

규칙:
- "응", "좋아", "그렇게 해", "진행해", "등록해줘" 등은 APPROVE
- "아니", "취소", "하지마" 등은 CANCEL
- "시간은 3시로", "제목 바꿔", "참석자 추가" 등은 MODIFY
- MODIFY일 경우 updated_action에 수정된 전체 action을 넣어라
- APPROVE일 경우 updated_action은 기존 pending_action 그대로 반환
- CANCEL일 경우 updated_action은 null
- JSON 외 텍스트 금지

반환 형식:
{{
  "followup_action": "APPROVE",
  "updated_action": null,
  "reply": "사용자에게 보여줄 짧은 응답"
}}
"""

        return self._json_call(prompt)

    def _json_call(self, prompt: str) -> dict:
        res = client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0,
            messages=[
                {"role": "user", "content": prompt}
            ],
        )

        raw = res.choices[0].message.content.strip()

        try:
            return json.loads(raw)
        except Exception:
            return {
                "intent": "UNKNOWN",
                "confidence": 0,
                "reply": "명령을 이해하지 못했어요. 다시 말씀해 주세요.",
                "raw": raw,
            }