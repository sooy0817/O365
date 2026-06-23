import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.auth.ms_graph_token_service import acquire_access_token
from app.db.database import SessionLocal
from app.db.models.auth_link_session import AuthLinkSession
from app.teams.teams_command_router import TeamsCommandRouter


ROOT = Path(__file__).parents[1]


def get_latest_linked_session() -> AuthLinkSession | None:
    db = SessionLocal()
    try:
        return (
            db.query(AuthLinkSession)
            .filter(AuthLinkSession.ms_user_id.is_not(None))
            .order_by(AuthLinkSession.linked_at.desc())
            .first()
        )
    finally:
        db.close()


async def run(message: str) -> int:
    session = get_latest_linked_session()
    if session is None or not session.ms_user_id:
        print("No linked authentication session found")
        return 2

    access_token, error = acquire_access_token(link_code=session.link_code)
    if error or not access_token:
        print("Authentication failed:", error or "No access token")
        return 2

    response = await TeamsCommandRouter().handle_message(
        user_id=session.ms_user_id,
        text=message,
        access_token=access_token,
        conversation_id="teams-bot-smoke",
    )
    print(response)
    print("\nRendered response type:", type(response).__name__)
    return 0 if isinstance(response, str) else 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--message", default="오늘 일정 알려줘")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    return asyncio.run(run(args.message))


if __name__ == "__main__":
    raise SystemExit(main())
