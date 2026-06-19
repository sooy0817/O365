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
    print("[Teams Router] /teams/messages called")

    raw_body = await request.body()
    print("[Teams Router] raw body:", raw_body[:500])

    if not raw_body:
        print("[Teams] empty body")
        return Response(status_code=200)

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        print("[Teams] invalid json body:", raw_body)
        return Response(status_code=200)

    print("[Teams Router] activity type:", body.get("type"))
    print("[Teams Router] from:", body.get("from"))

    activity = Activity().deserialize(body)
    auth_header = request.headers.get("Authorization", "")

    async def aux_func(turn_context):
        print("[Teams Router] aux_func called")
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