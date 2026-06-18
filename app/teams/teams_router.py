import json
from fastapi import APIRouter, Request, Response
from botbuilder.schema import Activity

from app.teams.teams_bot import TeamsNotificationBot
from app.teams.teams_adapter import adapter
from app.teams.conversation_store import get_all_conversations
from app.teams.teams_service import send_test_message

router = APIRouter(
    prefix="/teams",
    tags=["teams"]
)

bot = TeamsNotificationBot()


@router.post("/messages")
async def messages(request: Request):
    raw_body = await request.body()

    if not raw_body:
        print("[Teams] empty body")
        return Response(status_code=200)

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        print("[Teams] invalid json body:", raw_body)
        return Response(status_code=200)

    activity = Activity().deserialize(body)
    auth_header = request.headers.get("Authorization", "")

    async def aux_func(turn_context):
        await bot.on_turn(turn_context)

    await adapter.process_activity(
        activity,
        auth_header,
        aux_func,
    )

    return Response(status_code=201)


@router.get("/conversations")
def list_conversations():
    return {
        "users": list(get_all_conversations().keys())
    }


@router.post("/test-send/{user_id}")
async def test_send(user_id: str):
    return await send_test_message(user_id)