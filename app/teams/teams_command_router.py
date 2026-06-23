from app.agent.contracts import Channel
from app.agent.orchestrator import O365Orchestrator
from app.teams.teams_response_renderer import render_teams_response


class TeamsCommandRouter:
    def __init__(self, agent=None):
        self.agent = agent or O365Orchestrator()

    async def handle_message(
        self,
        user_id: str,
        text: str,
        access_token: str,
        conversation_id: str | None = None,
    ) -> str:
        print("[Teams Command Router] graph agent start")
        print("[Teams Command Router] access_token exists:", bool(access_token))

        reply = await self.agent.run(
            user_id=user_id,
            user_message=text,
            access_token=access_token,
            conversation_id=conversation_id or user_id,
            channel=Channel.TEAMS,
        )

        payload = reply.get("payload") if isinstance(reply, dict) else None
        payload_type = payload.get("type") if isinstance(payload, dict) else "text"
        print("[Teams Command Router] response type:", payload_type)

        return render_teams_response(reply)
