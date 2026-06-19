from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import ChannelAccount

from app.teams.conversation_store import save_conversation_reference

class TeamsNotificationBot(ActivityHandler):
    async def on_turn(self, turn_context: TurnContext):
        print("[Teams Bot] on_turn called")
        print("[Teams Bot] activity type:", turn_context.activity.type)
        await super().on_turn(turn_context)

    async def on_message_activity(self, turn_context: TurnContext):
        print("[Teams Bot] on_message_activity called")

        user: ChannelAccount = turn_context.activity.from_property
        print("[Teams Bot] user:", user)

        user_id = user.aad_object_id or user.id
        print("[Teams Bot] user_id:", user_id)

        reference = TurnContext.get_conversation_reference(turn_context.activity)
        save_conversation_reference(user_id, reference)

        await turn_context.send_activity(
            "O365 Assistant 봇 연결 완료! 이제 개인 일정 알림을 받을 수 있어요."
        )
    
    async def on_members_added_activity(
        self,
        members_added: list[ChannelAccount],
        turn_context: TurnContext,
    ):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                user_id = member.aad_object_id or member.id
                reference = TurnContext.get_conversation_reference(turn_context.activity)
                save_conversation_reference(user_id, reference)

                await turn_context.send_activity(
                    "O365 Assistant가 Teams에 추가됐어요. 개인 일정 알림 준비 완료!"
                )