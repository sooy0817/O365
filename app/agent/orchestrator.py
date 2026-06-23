import copy
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.agent.contracts import (
    AgentDomain,
    Channel,
    PendingAction,
    RouteDecision,
    RouteSource,
)
from app.agent.pending_action_store import PendingActionStore
from app.agent.routing.follow_up import (
    is_calendar_approval,
    is_calendar_cancellation,
    is_calendar_follow_up,
)
from app.observability.langfuse_tracing import trace_request


class O365Orchestrator:
    def __init__(
        self,
        router: Any | None = None,
        calendar_agent: Any | None = None,
        legacy_agent: Any | None = None,
        pending_action_store: PendingActionStore | None = None,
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
        self.pending_actions = pending_action_store or PendingActionStore()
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
            pending_action = self.pending_actions.get(conversation_key)

            if pending_action and is_calendar_cancellation(user_message):
                self.pending_actions.cancel(conversation_key)
                response = self._cancelled_pending_action_response()
                trace.update(
                    output=self._trace_output(response),
                    metadata={
                        "route_domain": AgentDomain.CALENDAR.value,
                        "route_source": RouteSource.PENDING_ACTION.value,
                        "pending_action_cancelled": True,
                    },
                )
                return response

            if pending_action and is_calendar_approval(user_message):
                claimed_action = self.pending_actions.claim(conversation_key)
                if claimed_action is None:
                    response = self._no_pending_action_response()
                else:
                    self.active_domains[conversation_key] = AgentDomain.CALENDAR
                    response = await self.calendar_agent.execute_pending_action(
                        user_id=user_id,
                        access_token=access_token,
                        pending_action=claimed_action,
                    )
                    response = self._capture_calendar_pending_action(
                        conversation_key=conversation_key,
                        response=response,
                    )

                trace.update(
                    output=self._trace_output(response),
                    metadata={
                        "route_domain": AgentDomain.CALENDAR.value,
                        "route_source": RouteSource.PENDING_ACTION.value,
                        "pending_action_executed": claimed_action is not None,
                    },
                )
                return response

            if (
                pending_action is None
                and active_domain == AgentDomain.CALENDAR
                and is_calendar_follow_up(user_message)
            ):
                response = self._no_pending_action_response()
                trace.update(
                    output=self._trace_output(response),
                    metadata={
                        "route_domain": AgentDomain.CALENDAR.value,
                        "route_source": RouteSource.ACTIVE_DOMAIN.value,
                        "pending_action_missing": True,
                    },
                )
                return response

            if pending_action is not None:
                self.pending_actions.cancel(conversation_key)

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
                response = self._capture_calendar_pending_action(
                    conversation_key=conversation_key,
                    response=response,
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

    def _capture_calendar_pending_action(
        self,
        conversation_key: str,
        response: dict,
    ) -> dict:
        if not isinstance(response, dict):
            return response

        payload = response.get("payload")
        if not isinstance(payload, dict):
            return response
        if payload.get("type") != "calendar_conflict":
            return response

        data = payload.get("data")
        if not isinstance(data, dict):
            return response
        status = str(data.get("status", "")).upper()
        event = data.get("event")
        if status not in {"AVAILABLE", "CONFLICT"} or not isinstance(event, dict):
            return response
        if not event.get("title") or not event.get("start"):
            return response

        now = datetime.now(timezone.utc)
        ttl_seconds = self._confirmation_ttl_seconds()
        action_name = (
            "force_create_calendar_event"
            if status == "CONFLICT"
            else "create_calendar_event"
        )
        pending_action = PendingAction(
            action_id=str(uuid.uuid4()),
            domain=AgentDomain.CALENDAR,
            action=action_name,
            arguments={
                "title": event.get("title"),
                "start": event.get("start"),
                "end": event.get("end"),
                "description": event.get("description") or "",
                "attendees": event.get("attendees") or None,
            },
            created_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
        self.pending_actions.put(conversation_key, pending_action)

        updated = copy.deepcopy(response)
        updated["success"] = True
        updated["error"] = None
        updated_payload = updated["payload"]
        updated_data = updated_payload.setdefault("data", {})
        updated_data["pending_action"] = {
            "action_id": pending_action.action_id,
            "expires_at": pending_action.expires_at.isoformat(),
        }

        if status == "AVAILABLE":
            updated_payload["type"] = "calendar_create_confirm_required"
            updated_payload["title"] = "일정 등록 확인"
            updated_payload["message"] = "겹치는 일정이 없습니다. 이 일정을 등록할까요?"
        else:
            updated_payload["title"] = "일정 충돌 확인"
            updated_payload["message"] = "겹치는 일정이 있습니다. 그래도 이 일정을 등록할까요?"

        return updated

    @staticmethod
    def _confirmation_ttl_seconds() -> int:
        try:
            return max(30, int(os.getenv("CALENDAR_CONFIRMATION_TTL_SECONDS", "600")))
        except ValueError:
            return 600

    @staticmethod
    def _no_pending_action_response() -> dict:
        return {
            "success": True,
            "payload": {
                "type": "text",
                "title": None,
                "message": "현재 승인 대기 중인 일정 작업이 없습니다. 일정을 다시 요청해 주세요.",
                "data": {},
            },
            "error": None,
        }

    @staticmethod
    def _cancelled_pending_action_response() -> dict:
        return {
            "success": True,
            "payload": {
                "type": "text",
                "title": None,
                "message": "일정 등록 요청을 취소했습니다.",
                "data": {},
            },
            "error": None,
        }
