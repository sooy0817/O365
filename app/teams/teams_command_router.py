from app.agent.o365_graph_agent import O365GraphAgent


class TeamsCommandRouter:
    def __init__(self):
        self.agent = O365GraphAgent()

    async def handle_message(
        self,
        user_id: str,
        text: str,
        access_token: str,
    ) -> str:
        print("[Teams Command Router] graph agent start")
        print("[Teams Command Router] user_id:", user_id)
        print("[Teams Command Router] text:", text)
        print("[Teams Command Router] access_token exists:", bool(access_token))

        reply = await self.agent.run(
            user_id=user_id,
            user_message=text,
            access_token=access_token,
        )

        print("[Teams Command Router] graph agent reply:", reply)

        return reply