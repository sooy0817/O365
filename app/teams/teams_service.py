from datetime import datetime

from botbuilder.core import TurnContext
from botbuilder.schema import (
    Activity,
    ConversationAccount,
    ChannelAccount,
    ConversationReference,
)

from app.calendar.calendar_service import CalendarService
from app.db.database import SessionLocal
from app.teams.teams_adapter import adapter, BOT_APP_ID
from app.teams.teams_conversation_repository import TeamsConversationRepository


OAUTH_CONNECTION_NAME = "O365Connection"


RULE_TYPE_LABELS = {
    "DAILY_SUMMARY": "📅 오늘 일정 요약",
    "REMAINING_SCHEDULE": "⏰ 남은 일정 알림",
    "TODO_REMINDER": "✅ 미완료 작업 알림",
}


def _build_conversation_reference(row) -> ConversationReference:
    return ConversationReference(
        activity_id=None,
        user=ChannelAccount(
            id=row.teams_user_id,
            name=row.user_name,
            aad_object_id=row.user_id,
        ),
        bot=ChannelAccount(
            id=row.bot_id,
        ),
        conversation=ConversationAccount(
            id=row.conversation_id,
        ),
        channel_id=row.channel_id,
        service_url=row.service_url,
    )


def _get_conversation_reference_from_db(
    user_id: str,
) -> ConversationReference | None:
    db = SessionLocal()

    try:
        repo = TeamsConversationRepository(db)
        row = repo.find_by_user_id(user_id)

        if not row:
            return None

        return _build_conversation_reference(row)

    finally:
        db.close()


def _format_event_time(event: dict) -> str:
    start = event.get("start", {}).get("dateTime", "")
    end = event.get("end", {}).get("dateTime", "")

    start_text = start[11:16] if len(start) >= 16 else ""
    end_text = end[11:16] if len(end) >= 16 else ""

    if start_text and end_text:
        return f"{start_text} ~ {end_text}"

    return "시간 미정"


def _get_rule_label(rule_type: str, rule_title: str | None = None) -> str:
    if rule_type in RULE_TYPE_LABELS:
        return RULE_TYPE_LABELS[rule_type]

    if rule_title:
        return f"🔔 {rule_title}"

    return "🔔 정기 알림"


def _build_schedule_summary_message(
    events: list[dict],
    base_time: datetime,
    rule_type: str = "DAILY_SUMMARY",
    rule_title: str | None = None,
) -> str:
    base_time_text = base_time.strftime("%H:%M")
    label = _get_rule_label(rule_type, rule_title)

    if rule_type == "DAILY_SUMMARY":
        empty_text = "오늘 남은 일정이 없습니다."
        intro_text = f"오늘 남은 일정은 총 {len(events)}건입니다."
        footer_text = "좋은 하루 보내세요 🙂"
    elif rule_type == "REMAINING_SCHEDULE":
        empty_text = "현재 시각 이후 예정된 일정이 없습니다."
        intro_text = "현재 시각 이후 예정된 일정입니다."
        footer_text = f"총 {len(events)}건"
    else:
        empty_text = "현재 시각 이후 예정된 일정이 없습니다."
        intro_text = f"남은 일정은 총 {len(events)}건입니다."
        footer_text = f"총 {len(events)}건"

    lines = [
        "🤖 O365 Assistant",
        "",
        label,
        f"정기 알림 ({base_time_text})",
        "",
    ]

    if not events:
        lines.extend([
            empty_text,
            "",
            footer_text,
        ])
        return "\n".join(lines)

    lines.append(intro_text)
    lines.append("")

    for event in events:
        subject = event.get("subject", "제목 없음")
        time_text = _format_event_time(event)
        location = event.get("location", {}).get("displayName")

        lines.append(f"• {time_text}")
        lines.append(f"  {subject}")

        if location:
            lines.append(f"  📍 {location}")

        lines.append("")

    lines.append(footer_text)

    return "\n".join(lines)


async def send_teams_text_message(
    user_id: str,
    text: str,
):
    reference = _get_conversation_reference_from_db(user_id)

    if not reference:
        return {
            "success": False,
            "message": "conversation reference 없음",
        }

    async def callback(turn_context: TurnContext):
        await turn_context.send_activity(
            Activity(
                type="message",
                text=text,
            )
        )

    await adapter.continue_conversation(
        reference,
        callback,
        BOT_APP_ID,
    )

    return {
        "success": True,
        "message": "sent",
    }


async def send_my_schedule_summary_message(
    user_id: str,
    base_time: datetime | None = None,
    rule_type: str = "DAILY_SUMMARY",
    rule_title: str | None = None,
):
    reference = _get_conversation_reference_from_db(user_id)

    if not reference:
        return {
            "success": False,
            "message": "conversation reference 없음",
        }

    base_time = base_time or datetime.now()
    end_time = base_time.replace(
        hour=23,
        minute=59,
        second=59,
        microsecond=0,
    )

    result = {
        "success": False,
        "message": None,
    }

    async def callback(turn_context: TurnContext):
        token_response = await turn_context.adapter.get_user_token(
            turn_context,
            OAUTH_CONNECTION_NAME,
        )

        if not token_response or not token_response.token:
            await turn_context.send_activity(
                "Microsoft 계정 연결이 필요해요. Teams에서 먼저 로그인해 주세요."
            )
            result["success"] = False
            result["message"] = "token 없음"
            return

        service = CalendarService(
            access_token=token_response.token,
            ms_user_id=user_id,
        )

        events = service.get_events_between(
            start=base_time,
            end=end_time,
        )

        message = _build_schedule_summary_message(
            events=events,
            base_time=base_time,
            rule_type=rule_type,
            rule_title=rule_title,
        )

        await turn_context.send_activity(
            Activity(
                type="message",
                text=message,
            )
        )

        result["success"] = True
        result["message"] = "sent"

    await adapter.continue_conversation(
        reference,
        callback,
        BOT_APP_ID,
    )

    return result


async def send_my_daily_summary_message(
    user_id: str,
    base_time: datetime | None = None,
):
    return await send_my_schedule_summary_message(
        user_id=user_id,
        base_time=base_time,
        rule_type="DAILY_SUMMARY",
        rule_title="오늘 일정 요약",
    )


async def send_test_message(user_id: str):
    return await send_teams_text_message(
        user_id=user_id,
        text="Teams 개인 알림 테스트 성공",
    )