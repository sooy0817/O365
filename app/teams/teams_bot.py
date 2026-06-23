from botbuilder.core import ActivityHandler, TurnContext, CardFactory
from botbuilder.schema import (
    Activity,
    ActivityTypes,
    ChannelAccount,
    SigninCard,
    CardAction,
    ActionTypes,
)

from app.db.database import SessionLocal
from app.notification.notification_rule_repository import NotificationRuleRepository
from app.teams.teams_conversation_repository import TeamsConversationRepository
from app.teams.teams_command_router import TeamsCommandRouter


class TeamsNotificationBot(ActivityHandler):
    command_router = TeamsCommandRouter()

    async def on_turn(self, turn_context: TurnContext):
        activity = turn_context.activity

        print("[Teams Bot] on_turn called")
        print("[Teams Bot] activity type:", activity.type)
        print("[Teams Bot] activity name:", getattr(activity, "name", None))
        print("[Teams Bot] activity value:", getattr(activity, "value", None))

        await super().on_turn(turn_context)

    async def on_message_activity(self, turn_context: TurnContext):
        activity = turn_context.activity
        user: ChannelAccount = activity.from_property
        bot: ChannelAccount = activity.recipient
        conversation = activity.conversation

        user_id = user.aad_object_id or user.id
        tenant_id = self._get_tenant_id(activity)
        text = (activity.text or "").strip()
        if text in ["로그아웃", "재로그인", "토큰초기화"]:
            print("[Teams Auth] 로그아웃 요청")
            
            from app.db.repositories.ms_user_token_repository import MsUserTokenRepository
            
            db = SessionLocal()
            try:
                MsUserTokenRepository(db).delete_by_ms_user_id(user_id)
                await turn_context.send_activity(
                    "Microsoft 연결을 초기화했어요. 다시 메시지를 보내면 로그인 링크가 뜰 거예요."
                )
            except Exception as e:
                print("[Teams Auth] 로그아웃 ERROR:", repr(e))
                await turn_context.send_activity(
                    "로그아웃 처리 중 오류가 발생했어요. 서버 로그를 확인해 주세요."
                )
            finally:
                db.close()
            
            return
        self._save_conversation(
            user_id=user_id,
            teams_user_id=user.id,
            user_name=user.name,
            conversation_id=conversation.id,
            service_url=activity.service_url,
            channel_id=activity.channel_id,
            tenant_id=tenant_id,
            bot_id=bot.id if bot else None,
        )

        # 1. 웹 인증 기반 토큰 획득 시도 (link_code 방식)
        from app.auth.ms_graph_token_service import get_access_token_by_user_id
        
        access_token = get_access_token_by_user_id(user_id)
        
        # 2. 토큰 없으면 로그인 링크 생성
        if not access_token:
            print("[Teams Auth] token 없음. 로그인 링크 생성")
            
            from app.auth.link_code_service import create_link_session, make_login_url
            
            link_code = create_link_session()
            login_url = make_login_url(link_code)
            
            # link_code를 user_id와 연결
            db = SessionLocal()
            try:
                from app.db.repositories.auth_link_session_repository import AuthLinkSessionRepository
                AuthLinkSessionRepository(db).link_to_ms_user(link_code, user_id)
            finally:
                db.close()
            
            await turn_context.send_activity(
                f"Microsoft 계정 연결이 필요해요.\n\n"
                f"👉 로그인하기: {login_url}\n\n"
                f"로그인 후 다시 메시지를 보내주세요."
            )
            return

        # 3. 토큰 있으면 Agent 실행
        print("[Teams OAuth] token 획득 성공")
        print("[ACCESS TOKEN]")
        print(access_token)
        
        # 기본 08:45 알림 생성
        self._ensure_default_notification(user_id)

        try:
            reply = await self.command_router.handle_message(
                user_id=user_id,
                text=text,
                access_token=access_token,
            )
        except Exception as e:
            print("[Teams Command Router Error]", repr(e))
            reply = "요청을 처리하는 중 오류가 발생했어요. 서버 로그를 확인해 주세요."

        await turn_context.send_activity(reply)

    async def on_members_added_activity(
        self,
        members_added: list[ChannelAccount],
        turn_context: TurnContext,
    ):
        activity = turn_context.activity
        bot = activity.recipient
        conversation = activity.conversation
        tenant_id = self._get_tenant_id(activity)

        for member in members_added:
            if member.id == bot.id:
                continue

            user_id = member.aad_object_id or member.id

            self._save_conversation(
                user_id=user_id,
                teams_user_id=member.id,
                user_name=member.name,
                conversation_id=conversation.id,
                service_url=activity.service_url,
                channel_id=activity.channel_id,
                tenant_id=tenant_id,
                bot_id=bot.id if bot else None,
            )

        await turn_context.send_activity(
            "O365 Assistant가 Teams에 추가됐어요.\n"
            "일정 조회를 사용하려면 메시지를 보내고 Microsoft 로그인을 완료해 주세요."
        )

    def _ensure_default_notification(self, user_id: str):
        db = SessionLocal()

        try:
            repo = NotificationRuleRepository(db)
            repo.ensure_default_daily_summary_rule(user_id)

        except Exception as e:
            print("[Notification Rule Error]", repr(e))

        finally:
            db.close()

    def _save_conversation(
        self,
        user_id: str,
        teams_user_id: str | None,
        user_name: str | None,
        conversation_id: str,
        service_url: str,
        channel_id: str,
        tenant_id: str | None,
        bot_id: str | None,
    ):
        db = SessionLocal()
        try:
            repo = TeamsConversationRepository(db)
            repo.save_or_update(
                user_id=user_id,
                teams_user_id=teams_user_id,
                user_name=user_name,
                conversation_id=conversation_id,
                service_url=service_url,
                channel_id=channel_id,
                tenant_id=tenant_id,
                bot_id=bot_id,
            )
        finally:
            db.close()

    def _get_tenant_id(self, activity) -> str | None:
        channel_data = activity.channel_data

        if not channel_data:
            return None

        tenant = channel_data.get("tenant")

        if not tenant:
            return None

        return tenant.get("id")