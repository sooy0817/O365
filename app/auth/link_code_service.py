import os
import secrets

from dotenv import load_dotenv

from app.db.database import SessionLocal
from app.db.repositories.auth_link_session_repository import AuthLinkSessionRepository

load_dotenv()

REDIRECT_URI = os.getenv("MS_REDIRECT_URI") or os.getenv("REDIRECT_URI")


def request_base_url():
    return (REDIRECT_URI or "").replace("/auth/callback", "")


def make_login_url(link_code: str):
    return f"{request_base_url()}/auth/login?link_code={link_code}"


def generate_link_code():
    return secrets.token_urlsafe(18)


def create_link_session():
    link_code = generate_link_code()

    db = SessionLocal()
    try:
        AuthLinkSessionRepository(db).create(link_code)
    finally:
        db.close()

    return link_code


def auth_required_response(message: str = "Microsoft account is not connected."):
    link_code = create_link_session()

    return {
        "success": False,
        "code": "MICROSOFT_ACCOUNT_NOT_CONNECTED",
        "message": message,
        "link_code": link_code,
        "login_url": make_login_url(link_code),
    }
