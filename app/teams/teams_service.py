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
        return f"{start_text}-{end_text}"

    return "시간 미정"


def _build_daily_summary_message(
    events: list[dict],
    base_time: datetime,
) -> str:
    base_time_text = base_time.strftime("%H:%M")

    if not events:
        return f"오늘 {base_time_text} 이후 남은 일정이 없어요."

    lines = [
        f"오늘 {base_time_text} 이후 남은 일정이에요.",
        "",
    ]

    for idx, event in enumerate(events, start=1):
        subject = event.get("subject", "제목 없음")
        time_text = _format_event_time(event)
        location = event.get("location", {}).get("displayName")

        line = f"{idx}. {time_text} {subject}"

        if location:
            line += f" @ {location}"

        lines.append(line)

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


async def send_my_daily_summary_message(
    user_id: str,
    base_time: datetime | None = None,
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

        message = _build_daily_summary_message(
            events=events,
            base_time=base_time,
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


async def send_test_message(user_id: str):
    return await send_teams_text_message(
        user_id=user_id,
        text="Teams 개인 알림 테스트 성공",
    )