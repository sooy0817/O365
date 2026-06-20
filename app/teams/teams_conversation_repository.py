from sqlalchemy.orm import Session

from app.db.models.teams_conversation_reference import TeamsConversationReference


class TeamsConversationRepository:
    def __init__(self, db: Session):
        self.db = db

    def save_or_update(
        self,
        user_id: str,
        teams_user_id: str,
        user_name: str | None,
        conversation_id: str,
        service_url: str,
        channel_id: str = "msteams",
        tenant_id: str | None = None,
        bot_id: str | None = None,
    ) -> TeamsConversationReference:
        reference = (
            self.db.query(TeamsConversationReference)
            .filter(TeamsConversationReference.user_id == user_id)
            .first()
        )

        if reference:
            reference.teams_user_id = teams_user_id
            reference.user_name = user_name
            reference.conversation_id = conversation_id
            reference.service_url = service_url
            reference.channel_id = channel_id
            reference.tenant_id = tenant_id
            reference.bot_id = bot_id
            reference.is_active = True
        else:
            reference = TeamsConversationReference(
                user_id=user_id,
                teams_user_id=teams_user_id,
                user_name=user_name,
                conversation_id=conversation_id,
                service_url=service_url,
                channel_id=channel_id,
                tenant_id=tenant_id,
                bot_id=bot_id,
                is_active=True,
            )
            self.db.add(reference)

        self.db.commit()
        self.db.refresh(reference)

        return reference

    def find_by_user_id(self, user_id: str) -> TeamsConversationReference | None:
        return (
            self.db.query(TeamsConversationReference)
            .filter(
                TeamsConversationReference.user_id == user_id,
                TeamsConversationReference.is_active == True,
            )
            .first()
        )

    def find_all_active(self) -> list[TeamsConversationReference]:
        return (
            self.db.query(TeamsConversationReference)
            .filter(TeamsConversationReference.is_active == True)
            .all()
        )t