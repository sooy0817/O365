import os
import uuid
import msal
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from dotenv import load_dotenv

load_dotenv()

router = APIRouter(prefix="/auth", tags=["auth"])

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
TENANT_ID = os.getenv("TENANT_ID", "common")

AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"
REDIRECT_URI = os.getenv("MS_REDIRECT_URI") or os.getenv("REDIRECT_URI")

SCOPES = [
    "User.Read",
    "Calendars.ReadWrite",
]


def build_msal_app():
    return msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=AUTHORITY,
        client_credential=CLIENT_SECRET,
    )


@router.get("/login")
def login():
    state = str(uuid.uuid4())

    auth_url = build_msal_app().get_authorization_request_url(
        scopes=SCOPES,
        state=state,
        redirect_uri=REDIRECT_URI,
        prompt="select_account",
    )

    return RedirectResponse(auth_url)


@router.get("/callback")
def callback(request: Request):
    code = request.query_params.get("code")

    if not code:
        return {"success": False, "message": "code 없음"}

    result = build_msal_app().acquire_token_by_authorization_code(
        code,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
    )

    if "access_token" not in result:
        return {"success": False, "error": result}

    # TODO: 여기서 DB에 사용자별 token 저장
    return {
        "success": True,
        "message": "Microsoft 계정 연결 완료",
        "account": result.get("id_token_claims", {}),
    }
