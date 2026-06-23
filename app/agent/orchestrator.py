import copy
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.agent.contracts import (
    AgentDomain,
    Channel,
    ConfirmationDecision,
    PendingAction,
    RouteDecision,
    RouteSource,
)
from app.agent.pending_action_store import PendingActionStore
from app.observability.langfuse_tracing import trace_request


class O365Orchestrator:
    def __init__(
        self,
        router: Any | None = None,
        calendar_agent: Any | None = None,
        general_agent: Any | None = None,
        pending_action_store: PendingActionStore | None = None,
        confirmation_resolver: Any | None = None,
        todo_agent: Any | None = None,
        lists_agent: Any | None = None,
        sales_agent: Any | None = None,
        notification_agent: Any | None = None,
        document_agent: Any | None = None,
    ):
        if router is None:
            from app.agent.routing.router import O365Router

            router = O365Router()
        if calendar_agent is None:
            from app.agent.domains.calendar.agent import CalendarAgent

            calendar_agent = CalendarAgent()
        if general_agent is None:
            from app.agent.domains.general.agent import GeneralAgent

            general_agent = GeneralAgent()
        if todo_agent is None:
            from app.agent.domains.todo.agent import TodoAgent

            todo_agent = TodoAgent()
        if lists_agent is None:
            from app.agent.domains.lists.agent import ListsAgent

            lists_agent = ListsAgent()
        if sales_agent is None:
            from app.agent.domains.sales.agent import SalesAgent

            sales_agent = SalesAgent()
        if notification_agent is None:
            from app.agent.domains.notification.agent import NotificationAgent

            notification_agent = NotificationAgent()
        if document_agent is None:
            from app.agent.domains.document.agent import DocumentAgent

            document_agent = DocumentAgent()

        self.router = router
        self.calendar_agent = calendar_agent
        self.general_agent = general_agent
        self.todo_agent = todo_agent
        self.lists_agent = lists_agent
        self.sales_agent = sales_agent
        self.notification_agent = notification_agent
        self.document_agent = document_agent
        self.domain_agents = {
            AgentDomain.CALENDAR: self.calendar_agent,
            AgentDomain.TODO: self.todo_agent,
            AgentDomain.LISTS: self.lists_agent,
            AgentDomain.SALES: self.sales_agent,
            AgentDomain.NOTIFICATION: self.notification_agent,
            AgentDomain.DOCUMENT: self.document_agent,
            AgentDomain.GENERAL: self.general_agent,
        }
        self.pending_actions = pending_action_store or PendingActionStore()
        self.confirmation_resolver = confirmation_resolver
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
            pending_action, pending_expired = self.pending_actions.get_with_status(
                conversation_key
            )

            if pending_expired:
                response = self._expired_pending_action_response()
                trace.update(
                    output=self._trace_output(response),
                    metadata={
                        "route_source": RouteSource.PENDING_ACTION.value,
                        "pending_action_expired": True,
                    },
                )
                return response

            if pending_action is not None:
                try:
                    resolution = await self._resolve_confirmation(
                        user_message=user_message,
                        pending_action=pending_action,
                    )
                except Exception as error:
                    print("[Confirmation Resolver Error]", error)
                    response = self._confirmation_unavailable_response()
                    trace.update(
                        output=self._trace_output(response),
                        metadata={
                            "route_domain": pending_action.domain.value,
                            "route_source": RouteSource.PENDING_ACTION.value,
                            "confirmation_error": type(error).__name__,
                        },
                        level="WARNING",
                        status_message="Confirmation classification failed",
                    )
                    return response

                if resolution.decision == ConfirmationDecision.REJECT:
                    self.pending_actions.cancel(conversation_key)
                    response = self._cancelled_pending_action_response(
                        pending_action.domain
                    )
                    trace.update(
                        output=self._trace_output(response),
                        metadata={
                            "route_domain": pending_action.domain.value,
                            "route_source": RouteSource.PENDING_ACTION.value,
                            "confirmation_decision": resolution.decision.value,
                            "confirmation_confidence": resolution.confidence,
                            "pending_action_cancelled": True,
                        },
                    )
                    return response

                if resolution.decision == ConfirmationDecision.APPROVE:
                    claimed_action = self.pending_actions.claim(conversation_key)
                    if claimed_action is None:
                        response = self._no_pending_action_response()
                    else:
                        self.active_domains[conversation_key] = claimed_action.domain
                        agent = self.domain_agents.get(claimed_action.domain)
                        if agent is None:
                            response = self._unsupported_domain_response(
                                claimed_action.domain
                            )
                        else:
                            response = await agent.execute_pending_action(
                                user_id=user_id,
                                access_token=access_token,
                                pending_action=claimed_action,
                            )
                        response = self._capture_pending_action(
                            conversation_key=conversation_key,
                            response=response,
                            domain=claimed_action.domain,
                        )

                    trace.update(
                        output=self._trace_output(response),
                        metadata={
                            "route_domain": pending_action.domain.value,
                            "route_source": RouteSource.PENDING_ACTION.value,
                            "confirmation_decision": resolution.decision.value,
                            "confirmation_confidence": resolution.confidence,
                            "pending_action_executed": claimed_action is not None,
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
                response = self._routing_error_response(error)
                trace.update(
                    output=self._trace_output(response),
                    metadata={"fallback": False, "router_error": type(error).__name__},
                    level="WARNING",
                    status_message="Router failed; request was not dispatched",
                )
                return response

            self.active_domains[conversation_key] = decision.domain
            trace.update(
                metadata={
                    "route_domain": decision.domain.value,
                    "route_source": decision.source.value,
                    "route_confidence": decision.confidence,
                    "fallback": decision.domain not in self.domain_agents,
                }
            )

            agent = self.domain_agents.get(decision.domain)
            if agent is not None:
                response = await agent.run(
                    user_id=user_id,
                    user_message=user_message,
                    access_token=access_token,
                    thread_id=conversation_key,
                )
                response = self._capture_pending_action(
                    conversation_key=conversation_key,
                    response=response,
                    domain=decision.domain,
                )
            else:
                response = self._unsupported_domain_response(decision.domain)

            trace.update(output=self._trace_output(response))
            return response

    def _capture_pending_action(
        self,
        conversation_key: str,
        response: dict,
        domain: AgentDomain,
    ) -> dict:
        if domain == AgentDomain.CALENDAR:
            return self._capture_calendar_pending_action(conversation_key, response)
        return self._capture_prepared_pending_action(
            conversation_key=conversation_key,
            response=response,
            domain=domain,
        )

    def _capture_prepared_pending_action(
        self,
        conversation_key: str,
        response: dict,
        domain: AgentDomain,
    ) -> dict:
        if not isinstance(response, dict):
            return response
        payload = response.get("payload")
        if not isinstance(payload, dict):
            return response
        data = payload.get("data")
        if not isinstance(data, dict):
            return response
        prepared = data.get("pending_action")
        if not isinstance(prepared, dict):
            return response
        action = prepared.get("action")
        arguments = prepared.get("arguments")
        if not isinstance(action, str) or not isinstance(arguments, dict):
            return response

        agent = self.domain_agents.get(domain)
        allowed_actions = getattr(agent, "execution_tool_names", set())
        if action not in allowed_actions:
            return self._unsupported_pending_action_response(domain, action)

        now = datetime.now(timezone.utc)
        pending_action = PendingAction(
            action_id=str(uuid.uuid4()),
            domain=domain,
            action=action,
            arguments=arguments,
            created_at=now,
            expires_at=now + timedelta(seconds=self._confirmation_ttl_seconds()),
        )
        self.pending_actions.put(conversation_key, pending_action)

        updated = copy.deepcopy(response)
        updated["success"] = True
        updated["error"] = None
        updated["payload"]["data"]["pending_action"] = {
            "action_id": pending_action.action_id,
            "expires_at": pending_action.expires_at.isoformat(),
        }
        return updated

    async def _route(
        self,
        user_message: str,
        active_domain: AgentDomain | None,
    ) -> RouteDecision:
        return await self.router.route(
            user_message=user_message,
            active_domain=active_domain,
        )

    async def _resolve_confirmation(
        self,
        user_message: str,
        pending_action: PendingAction,
    ):
        if self.confirmation_resolver is None:
            from app.agent.confirmation.resolver import ConfirmationResolver

            self.confirmation_resolver = ConfirmationResolver()

        return await self.confirmation_resolver.resolve(
            user_message=user_message,
            pending_action=pending_action,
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
    def _cancelled_pending_action_response(domain: AgentDomain) -> dict:
        return {
            "success": True,
            "payload": {
                "type": "text",
                "title": None,
                "message": f"{domain.value} 작업 요청을 취소했습니다.",
                "data": {},
            },
            "error": None,
        }

    @staticmethod
    def _confirmation_unavailable_response() -> dict:
        return {
            "success": False,
            "payload": {
                "type": "text",
                "title": None,
                "message": "승인 여부를 판단하지 못했습니다. 잠시 후 다시 답해주세요.",
                "data": {},
            },
            "error": "confirmation_unavailable",
        }

    @staticmethod
    def _expired_pending_action_response() -> dict:
        return {
            "success": False,
            "payload": {
                "type": "text",
                "title": None,
                "message": "승인 대기 시간이 만료되었습니다. 작업을 다시 요청해 주세요.",
                "data": {},
            },
            "error": "pending_action_expired",
        }

    @staticmethod
    def _unsupported_domain_response(domain: AgentDomain) -> dict:
        return {
            "success": False,
            "payload": {
                "type": "error",
                "title": "지원하지 않는 작업",
                "message": f"{domain.value} 승인 작업을 실행할 Agent가 없습니다.",
                "data": {},
            },
            "error": "unsupported_pending_action_domain",
        }

    @staticmethod
    def _unsupported_pending_action_response(
        domain: AgentDomain, action: str
    ) -> dict:
        return {
            "success": False,
            "payload": {
                "type": "error",
                "title": "지원하지 않는 승인 작업",
                "message": f"{domain.value}의 {action} 작업은 실행할 수 없습니다.",
                "data": {},
            },
            "error": "unsupported_pending_action",
        }

    @staticmethod
    def _routing_error_response(error: Exception) -> dict:
        return {
            "success": False,
            "payload": {
                "type": "error",
                "title": "요청 분류 오류",
                "message": "요청을 분류하지 못했습니다. 다시 시도해 주세요.",
                "data": {},
            },
            "error": str(error),
        }
