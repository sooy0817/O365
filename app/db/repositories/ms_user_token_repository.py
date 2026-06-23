from sqlalchemy.orm import Session

from app.db.models.ms_user_token import MsUserToken


class MsUserTokenRepository:
    def __init__(self, db: Session):
        self.db = db

    def upsert_token_cache(
        self,
        ms_user_id: str,
        ms_email: str | None,
        name: str | None,
        encrypted_token_cache: str,
    ) -> MsUserToken:
        token = self.find_by_ms_user_id(ms_user_id)

        if token:
            token.ms_email = ms_email
            token.name = name
            token.encrypted_token_cache = encrypted_token_cache
        else:
            token = MsUserToken(
                ms_user_id=ms_user_id,
                ms_email=ms_email,
                name=name,
                encrypted_token_cache=encrypted_token_cache,
            )
            self.db.add(token)

        self.db.commit()
        self.db.refresh(token)
        return token

    def find_by_ms_user_id(self, ms_user_id: str) -> MsUserToken | None:
        return (
            self.db.query(MsUserToken)
            .filter(MsUserToken.ms_user_id == ms_user_id)
            .first()
        )

    def delete_by_ms_user_id(self, ms_user_id: str) -> bool:
        """
        ms_user_id로 토큰 삭제 (로그아웃용)
        """
        token = self.find_by_ms_user_id(ms_user_id)
        
        if token:
            self.db.delete(token)
            self.db.commit()
            return True
        
        return False
