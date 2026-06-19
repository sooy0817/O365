from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models.auth_link_session import AuthLinkSession


class AuthLinkSessionRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, link_code: str) -> AuthLinkSession:
        session = AuthLinkSession(link_code=link_code)
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def find_by_link_code(self, link_code: str) -> AuthLinkSession | None:
        return (
            self.db.query(AuthLinkSession)
            .filter(AuthLinkSession.link_code == link_code)
            .first()
        )

    def ensure(self, link_code: str) -> AuthLinkSession:
        session = self.find_by_link_code(link_code)

        if session:
            return session

        return self.create(link_code)

    def link_to_ms_user(
        self,
        link_code: str,
        ms_user_id: str,
    ) -> AuthLinkSession:
        session = self.ensure(link_code)
        session.ms_user_id = ms_user_id
        session.linked_at = datetime.now()

        self.db.commit()
        self.db.refresh(session)
        return session
