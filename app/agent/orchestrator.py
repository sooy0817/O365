from typing import Any

from app.agent.contracts import AgentDomain, Channel, RouteDecision, RouteSource
from app.agent.routing.follow_up import is_calendar_follow_up
from app.observability.langfuse_tracing import trace_request


class O365Orchestrator:
    def __init__(
        self,
        router: Any | None = None,
        calendar_agent: Any | None = None,
        legacy_agent: Any | None = None,
    ):
        if router is None:
            from app.agent.routing.router import O365Router

            router = O365Router()
        if calendar_agent is None:
            from app.agent.domains.calendar.agent import CalendarAgent

            calendar_agent = CalendarAgent()
        if legacy_agent is None:
            from app.agent.o365_graph_agent import O365GraphAgent

            legacy_agent = O365GraphAgent()

        self.router = router
        self.calendar_agent = calendar_agent
        self.legacy_agent = legacy_agent
        self.active_domains: dict[str, AgentDomain] = {}

    async def run(
        self,
        user_id: str,
        user_message: str,
        access_token: str,
        conversation_id: str | None = None,
        channel: Channel | str = Channel.WEB_TAB,
    ) -> dict:
        channel_value = channel if isinstance(channel, Channel) else Channel(channel)
        conversation_key = self._conversation_key(
            channel=channel_value,
            conversation_id=conversation_id or user_id,
        )
        active_domain = self.active_domains.get(conversation_key)

        with trace_request(
            name="o365-request",
            user_id=user_id,
            session_id=conversation_key,
            input_data={"message": user_message},
            metadata={
                "channel": channel_value.value,
                "active_domain": active_domain.value if active_domain else None,
            },
            tags=["o365", channel_value.value.lower()],
        ) as trace:
            try:
                decision = await self._route(
                    user_message=user_message,
                    active_domain=active_domain,
                )
            except Exception as error:
                print("[O365 Router Error]", error)
                response = await self._run_legacy(
                    user_id=user_id,
                    user_message=user_message,
                    access_token=access_token,
                )
                trace.update(
                    output=self._trace_output(response),
                    metadata={"fallback": True, "router_error": type(error).__name__},
                    level="WARNING",
                    status_message="Router failed; legacy agent used",
                )
                return response

            self.active_domains[conversation_key] = decision.domain
            trace.update(
                metadata={
                    "route_domain": decision.domain.value,
                    "route_source": decision.source.value,
                    "route_confidence": decision.confidence,
                    "fallback": decision.domain != AgentDomain.CALENDAR,
                }
            )

            if decision.domain == AgentDomain.CALENDAR:
                response = await self.calendar_agent.run(
                    user_id=user_id,
                    user_message=user_message,
                    access_token=access_token,
                    thread_id=conversation_key,
                )
            else:
                response = await self._run_legacy(
                    user_id=user_id,
                    user_message=user_message,
                    access_token=access_token,
                )

            trace.update(output=self._trace_output(response))
            return response

    async def _route(
        self,
        user_message: str,
        active_domain: AgentDomain | None,
    ) -> RouteDecision:
        if (
            active_domain == AgentDomain.CALENDAR
            and is_calendar_follow_up(user_message)
        ):
            return RouteDecision(
                domain=AgentDomain.CALENDAR,
                confidence=1.0,
                reason="Calendar 대화의 짧은 후속 응답",
                source=RouteSource.ACTIVE_DOMAIN,
            )

        return await self.router.route(
            user_message=user_message,
            active_domain=active_domain,
        )

    async def _run_legacy(
        self,
        user_id: str,
        user_message: str,
        access_token: str,
    ) -> dict:
        return await self.legacy_agent.run(
            user_id=user_id,
            user_message=user_message,
            access_token=access_token,
        )

    @staticmethod
    def _conversation_key(channel: Channel, conversation_id: str) -> str:
        return f"{channel.value}:{conversation_id}"

    @staticmethod
    def _trace_output(response: Any) -> dict[str, Any]:
        if not isinstance(response, dict):
            return {"response_type": type(response).__name__}

        payload = response.get("payload")
        if not isinstance(payload, dict):
            return {
                "success": response.get("success"),
                "response_type": type(response).__name__,
            }

        return {
            "success": response.get("success"),
            "payload_type": payload.get("type"),
            "has_error": bool(response.get("error")),
        }
