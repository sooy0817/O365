from fastapi import APIRouter
from pydantic import BaseModel

from app.agent.contracts import Channel
from app.agent.orchestrator import O365Orchestrator
from app.auth.link_code_service import make_login_url
from app.auth.ms_graph_token_service import acquire_access_token
from app.db.database import SessionLocal
from app.db.repositories.auth_link_session_repository import AuthLinkSessionRepository

router = APIRouter(prefix="/tab", tags=["tab"])

agent = O365Orchestrator()


class ChatRequest(BaseModel):
    link_code: str
    message: str


@router.post("/chat")
async def chat(request: ChatRequest):
    # link_code로 access_token 획득
    access_token, error = acquire_access_token(link_code=request.link_code)
    
    if error or not access_token:
        # 인증 실패 시 로그인 URL 생성
        login_url = make_login_url(request.link_code)
        
        return {
            "reply": {
                "success": False,
                "payload": {
                    "type": "auth_required",
                    "title": "Microsoft 365 로그인 필요",
                    "message": "로그인이 만료되었거나 인증되지 않았습니다.",
                    "data": {
                        "login_url": login_url,
                        "link_code": request.link_code,
                    },
                },
                "error": str(error.get("message", "Authentication required")) if error else "No access token",
            }
        }
    
    # link_code로 ms_user_id 조회
    db = SessionLocal()
    try:
        repo = AuthLinkSessionRepository(db)
        session = repo.find_by_link_code(request.link_code)
        
        if not session or not session.ms_user_id:
            return {
                "reply": {
                    "success": False,
                    "payload": {
                        "type": "auth_required",
                        "title": "Microsoft 365 로그인 필요",
                        "message": "사용자 정보를 찾을 수 없습니다.",
                        "data": {
                            "login_url": make_login_url(request.link_code),
                            "link_code": request.link_code,
                        },
                    },
                    "error": "User not found",
                }
            }
        
        user_id = session.ms_user_id
    finally:
        db.close()

    # Agent 실행
    reply = await agent.run(
        user_id=user_id,
        user_message=request.message,
        access_token=access_token,
        conversation_id=request.link_code,
        channel=Channel.WEB_TAB,
    )

    return {"reply": reply}
