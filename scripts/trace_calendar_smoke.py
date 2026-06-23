import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from app.agent.contracts import Channel
from app.agent.orchestrator import O365Orchestrator
from app.auth.ms_graph_token_service import acquire_access_token
from app.db.database import SessionLocal
from app.db.models.auth_link_session import AuthLinkSession
from app.db.repositories.auth_link_session_repository import AuthLinkSessionRepository
from app.observability.langfuse_tracing import flush_langfuse


ROOT = Path(__file__).parents[1]


async def run_smoke(link_code: str, message: str) -> int:
    access_token, error = acquire_access_token(link_code=link_code)
    if error or not access_token:
        print("Authentication failed:", error or "No access token")
        return 2

    db = SessionLocal()
    try:
        session = AuthLinkSessionRepository(db).find_by_link_code(link_code)
        if not session or not session.ms_user_id:
            print("Authentication session has no Microsoft user ID")
            return 2
        user_id = session.ms_user_id
    finally:
        db.close()

    response = await O365Orchestrator().run(
        user_id=user_id,
        user_message=message,
        access_token=access_token,
        conversation_id=f"calendar-smoke:{link_code}",
        channel=Channel.WEB_TAB,
    )
    flush_langfuse()
    print(json.dumps(response, ensure_ascii=False, indent=2, default=str))
    return 0 if response.get("success", True) else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--link-code", default=None)
    parser.add_argument("--message", default="오늘 일정 알려줘")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")

    link_code = args.link_code
    if not link_code:
        db = SessionLocal()
        try:
            latest = (
                db.query(AuthLinkSession)
                .filter(AuthLinkSession.ms_user_id.is_not(None))
                .order_by(AuthLinkSession.linked_at.desc())
                .first()
            )
            if latest is None:
                print("No linked authentication session found")
                return 2
            link_code = latest.link_code
        finally:
            db.close()

    return asyncio.run(run_smoke(link_code, args.message))


if __name__ == "__main__":
    raise SystemExit(main())
