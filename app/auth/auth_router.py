import os
import uuid

import requests
from dotenv import load_dotenv
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.auth.auth_schema import (
    AuthStartResponse,
    AuthStatusResponse,
    CalendarActionResponse,
)
from app.auth.link_code_service import (
    auth_required_response,
    create_link_session,
    make_login_url,
    request_base_url,
)
from app.auth.ms_graph_token_service import (
    SCOPES,
    acquire_access_token,
    build_msal_app,
)
from app.auth.token_crypto import encrypt_token_cache
from app.db.database import SessionLocal
from app.db.repositories.auth_link_session_repository import AuthLinkSessionRepository
from app.db.repositories.ms_user_token_repository import MsUserTokenRepository

load_dotenv()

router = APIRouter(prefix="/auth", tags=["auth"])

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
TENANT_ID = os.getenv("TENANT_ID", "common")

REDIRECT_URI = os.getenv("REDIRECT_URI")

print("REDIRECT_URI =", REDIRECT_URI, flush=True)

def _simplify_event(event: dict):
    return {
        "id": event.get("id"),
        "subject": event.get("subject"),
        "start": event.get("start", {}).get("dateTime"),
        "end": event.get("end", {}).get("dateTime"),
        "timeZone": event.get("start", {}).get("timeZone"),
        "isAllDay": event.get("isAllDay"),
        "location": event.get("location", {}).get("displayName"),
        "attendees": [
            {
                "name": a.get("emailAddress", {}).get("name"),
                "email": a.get("emailAddress", {}).get("address"),
                "type": a.get("type"),
            }
            for a in event.get("attendees", [])
        ],
    }


def _graph_response(res: requests.Response):
    try:
        body = res.json()
    except ValueError:
        body = res.text

    if not res.ok:
        return {
            "success": False,
            "code": "MICROSOFT_GRAPH_ERROR",
            "status_code": res.status_code,
            "graph_response": str(body),
        }

    raw_events = body.get("value", []) if isinstance(body, dict) else []
    events = [_simplify_event(e) for e in raw_events]
    count = len(events)

    return {
        "success": True,
        "count": count,
        "message": (
            "등록된 일정이 없습니다."
            if count == 0
            else f"{count}개의 일정이 있습니다."
        ),
        "events": events,
    }

@router.get("/start", response_model=AuthStartResponse)
def start():
    print("1. start entered", flush=True)

    link_code = create_link_session()
    print(f"2. link_code={link_code}", flush=True)

    login_url = make_login_url(link_code)
    print(f"3. login_url={login_url}", flush=True)

    return {
        "success": True,
        "link_code": link_code,
        "login_url": login_url,
    }


@router.get("/login")
def login(link_code: str | None = None):
    state = link_code or str(uuid.uuid4())

    if link_code:
        db = SessionLocal()
        try:
            AuthLinkSessionRepository(db).ensure(link_code)
        finally:
            db.close()
    print("LOGIN REDIRECT_URI =", REDIRECT_URI, flush=True)
    auth_url = build_msal_app().get_authorization_request_url(
        scopes=SCOPES,
        state=state,
        redirect_uri=REDIRECT_URI,
    )

    return RedirectResponse(auth_url)


@router.get("/callback")
def callback(request: Request):
    code = request.query_params.get("code")
    state = request.query_params.get("state")

    if not code:
        return {"success": False, "message": "code is missing"}

    import msal

    cache = msal.SerializableTokenCache()
    app = build_msal_app(cache)

    print("AUTH CALLBACK: exchanging authorization code", flush=True)
    try:
        result = app.acquire_token_by_authorization_code(
            code,
            scopes=SCOPES,
            redirect_uri=REDIRECT_URI,
        )
    except requests.RequestException as exc:
        print(f"AUTH CALLBACK: token exchange failed: {exc}", flush=True)
        return {
            "success": False,
            "code": "MICROSOFT_TOKEN_REQUEST_FAILED",
            "message": str(exc),
        }

    print("AUTH CALLBACK: token exchange completed", flush=True)

    if "access_token" not in result:
        return {"success": False, "error": result}

    claims = result.get("id_token_claims", {})
    ms_user_id = claims.get("oid")
    ms_email = claims.get("preferred_username")
    name = claims.get("name")

    if not ms_user_id:
        return {
            "success": False,
            "message": "Microsoft user id was not found.",
            "claims": claims,
        }

    print("AUTH CALLBACK: encrypting token cache", flush=True)
    encrypted_cache = encrypt_token_cache(cache.serialize())

    db = SessionLocal()
    try:
        token_repo = MsUserTokenRepository(db)
        print("AUTH CALLBACK: saving token cache", flush=True)
        token_repo.upsert_token_cache(
            ms_user_id=ms_user_id,
            ms_email=ms_email,
            name=name,
            encrypted_token_cache=encrypted_cache,
        )

        print("AUTH CALLBACK: token cache saved", flush=True)

        if state:
            link_repo = AuthLinkSessionRepository(db)
            link = link_repo.find_by_link_code(state)

            if link:
                link_repo.link_to_ms_user(state, ms_user_id)
    finally:
        db.close()

    return {
        "success": True,
        "message": "Microsoft account connected.",
        "link_code": state if state else None,
        "ms_user_id": ms_user_id,
        "ms_email": ms_email,
        "name": name,
    }


@router.get("/status", response_model=AuthStatusResponse)
def status(link_code: str):
    db = SessionLocal()
    try:
        link = AuthLinkSessionRepository(db).find_by_link_code(link_code)

        if not link:
            return {
                "success": True,
                "connected": False,
                "link_code": link_code,
                "login_url": make_login_url(link_code),
            }

        if not link.ms_user_id:
            return {
                "success": True,
                "connected": False,
                "link_code": link_code,
                "login_url": make_login_url(link_code),
            }

        token = MsUserTokenRepository(db).find_by_ms_user_id(link.ms_user_id)

        return {
            "success": True,
            "connected": token is not None,
            "link_code": link_code,
            "ms_user_id": link.ms_user_id,
            "ms_email": token.ms_email if token else None,
            "name": token.name if token else None,
            "login_url": None if token else make_login_url(link_code),
        }
    finally:
        db.close()


@router.get("/me/events", response_model=CalendarActionResponse)
def get_my_events(link_code: str):
    """
    Get user's calendar events using link_code authentication.
    
    Args:
        link_code: Required authentication link code from /auth/start or /auth/status
    
    Returns:
        CalendarActionResponse with list of calendar events
    """
    access_token, error = acquire_access_token(link_code=link_code)

    if error:
        error["login_url"] = make_login_url(link_code)
        return error

    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    res = requests.get(
        "https://graph.microsoft.com/v1.0/me/events",
        headers=headers,
        timeout=30,
    )

    return _graph_response(res)
