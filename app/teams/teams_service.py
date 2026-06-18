from botbuilder.core import TurnContext
from botbuilder.schema import Activity

from app.teams.conversation_store import get_conversation_reference
from app.teams.teams_adapter import adapter, BOT_APP_ID


async def send_teams_message(user_id: str, text: str):
    reference = get_conversation_reference(user_id)

    if not reference:
        return {"success": False, "message": "conversation reference 없음"}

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

    return {"success": True}


async def send_test_message(user_id: str):
    return await send_teams_message(
        user_id=user_id,
        text="Teams 개인 알림 테스트 성공",
    )