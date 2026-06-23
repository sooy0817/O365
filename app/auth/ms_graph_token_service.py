import os

import msal
import requests
from dotenv import load_dotenv

from app.auth.token_crypto import decrypt_token_cache, encrypt_token_cache
from app.db.database import SessionLocal
from app.db.models.ms_user_token import MsUserToken
from app.db.repositories.auth_link_session_repository import AuthLinkSessionRepository
from app.db.repositories.ms_user_token_repository import MsUserTokenRepository

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
TENANT_ID = os.getenv("TENANT_ID", "common")
AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"

SCOPES = [
    "User.Read",
    "Calendars.ReadWrite",
    "Tasks.ReadWrite",
    "Files.Read.All",
    "Sites.Read.All",
    "Team.ReadBasic.All",
    "Group.Read.All",
    "Mail.ReadWrite",
    "Mail.Send",
]


class TimeoutSession(requests.Session):
    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", 15)
        return super().request(method, url, **kwargs)


def build_msal_app(token_cache: msal.SerializableTokenCache | None = None):
    return msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=AUTHORITY,
        client_credential=CLIENT_SECRET,
        token_cache=token_cache,
    )


def find_account(app: msal.ConfidentialClientApplication, ms_user_id: str):
    accounts = app.get_accounts()

    for account in accounts:
        if account.get("local_account_id") == ms_user_id:
            return account

    return accounts[0] if accounts else None


def get_token_record(
    ms_user_id: str | None = None,
    link_code: str | None = None,
) -> MsUserToken | None:
    db = SessionLocal()
    try:
        token_repo = MsUserTokenRepository(db)

        if ms_user_id:
            return token_repo.find_by_ms_user_id(ms_user_id)

        if link_code:
            link = AuthLinkSessionRepository(db).find_by_link_code(link_code)

            if not link or not link.ms_user_id:
                return None

            return token_repo.find_by_ms_user_id(link.ms_user_id)

        return None
    finally:
        db.close()


def acquire_access_token(
    ms_user_id: str | None = None,
    link_code: str | None = None,
) -> tuple[str | None, dict | None]:
    token_record = get_token_record(ms_user_id=ms_user_id, link_code=link_code)

    if not token_record:
        return None, {
            "success": False,
            "code": "MICROSOFT_ACCOUNT_NOT_CONNECTED",
            "message": "Microsoft account is not connected.",
        }

    cache = msal.SerializableTokenCache()
    cache.deserialize(decrypt_token_cache(token_record.encrypted_token_cache))
    app = build_msal_app(cache)
    account = find_account(app, token_record.ms_user_id)

    if not account:
        return None, {
            "success": False,
            "code": "MSAL_ACCOUNT_NOT_FOUND",
            "message": "No account was found in the stored token cache.",
        }

    result = app.acquire_token_silent(SCOPES, account=account)

    if "access_token" not in result:
        return None, {"success": False, "error": result}

    if cache.has_state_changed:
        encrypted_cache = encrypt_token_cache(cache.serialize())
        db = SessionLocal()
        try:
            MsUserTokenRepository(db).upsert_token_cache(
                ms_user_id=token_record.ms_user_id,
                ms_email=token_record.ms_email,
                name=token_record.name,
                encrypted_token_cache=encrypted_cache,
            )
        finally:
            db.close()

    return result["access_token"], None


def get_access_token_by_user_id(ms_user_id: str) -> str | None:
    """
    ms_user_id로 access_token 조회 (Teams Bot용 헬퍼 함수)
    """
    access_token, error = acquire_access_token(ms_user_id=ms_user_id)
    return access_token
