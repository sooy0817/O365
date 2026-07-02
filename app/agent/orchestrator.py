import copy
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.agent.contracts import (
    AgentDomain,
    Channel,
    ClarificationDecision,
    ClarificationResolution,
    ClarificationType,
    ClarificationOption,
    ConfirmationDecision,
    DomainCandidateScore,
    PendingAction,
    PendingClarification,
    RouteAssessment,
    RouteDecision,
    RouteSource,
)
from app.agent.pending_action_store import PendingActionStore
from app.agent.pending_clarification_store import PendingClarificationStore
from app.observability.langfuse_tracing import trace_request, trace_step


class O365Orchestrator:
    def __init__(
        self,
        router: Any | None = None,
        calendar_agent: Any | None = None,
        general_agent: Any | None = None,
        pending_action_store: PendingActionStore | None = None,
        confirmation_resolver: Any | None = None,
        pending_clarification_store: PendingClarificationStore | None = None,
        clarification_resolver: Any | None = None,
        route_validator: Any | None = None,
        route_clarification_builder: Any | None = None,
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
        self.pending_clarifications = (
            pending_clarification_store or PendingClarificationStore()
        )
        self.clarification_resolver = clarification_resolver
        if route_validator is None:
            from app.agent.routing.route_validation import RouteValidator
            from app.agent.routing.validators.lists_route_validator import (
                ListsRouteValidator,
            )
            from app.agent.routing.validators.sales_route_validator import (
                SalesRouteValidator,
            )

            route_validator = RouteValidator(
                validators={
                    AgentDomain.SALES: SalesRouteValidator(),
                    AgentDomain.LISTS: ListsRouteValidator(),
                }
            )
        if route_clarification_builder is None:
            from app.agent.routing.route_clarification_builder import (
                RouteClarificationBuilder,
            )

            route_clarification_builder = RouteClarificationBuilder()
        self.route_validator = route_validator
        self.route_clarification_builder = route_clarification_builder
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

            pending_clarification, clarification_expired = (
                self.pending_clarifications.get_with_status(conversation_key)
            )
            if clarification_expired:
                response = self._expired_clarification_response()
                trace.update(
                    output=self._trace_output(response),
                    metadata={"pending_clarification_expired": True},
                )
                return response

            if (
                pending_clarification is not None
                and self._looks_like_new_request_during_clarification(
                    user_message=user_message,
                    pending=pending_clarification,
                )
            ):
                self.pending_clarifications.cancel(conversation_key)
                pending_clarification = None

            if pending_clarification is not None:
                clarification_trace_meta = self._clarification_trace_meta(
                    pending_clarification
                )
                try:
                    resolution = await self._resolve_clarification(
                        user_message=user_message,
                        pending=pending_clarification,
                    )
                except Exception as error:
                    print("[Clarification Resolver Error]", repr(error))
                    response = self._clarification_unavailable_response()
                    trace.update(
                        output=self._trace_output(response),
                        metadata={
                            "clarification_error": type(error).__name__,
                            **clarification_trace_meta,
                        },
                        level="WARNING",
                    )
                    return response

                if (
                    resolution.decision in {
                        ClarificationDecision.REASK,
                        ClarificationDecision.RESOLVED,
                    }
                    and pending_clarification.domain == AgentDomain.SALES
                    and pending_clarification.allow_free_text
                    and pending_clarification.expected_slot
                    and resolution.selected_option_id is None
                ):
                    free_text_patch = await self._resolve_sales_free_text_clarification(
                        user_message=user_message,
                        pending=pending_clarification,
                        base_arguments=dict(pending_clarification.base_arguments or {}),
                    )
                    if free_text_patch:
                        resolution = ClarificationResolution(
                            decision=ClarificationDecision.RESOLVED,
                            confidence=0.9,
                            reason="sales free-text clarification resolved",
                            arguments_patch=free_text_patch,
                        )

                if resolution.decision == ClarificationDecision.CANCEL:
                    self.pending_clarifications.cancel(conversation_key)
                    response = self._cancelled_clarification_response()
                    trace.update(
                        output=self._trace_output(response),
                        metadata={
                            **clarification_trace_meta,
                            **self._clarification_resolution_trace_meta(resolution),
                        },
                    )
                    return response

                if resolution.decision == ClarificationDecision.REASK:
                    response = self._pending_clarification_response(
                        pending_clarification,
                        message="선택을 정확히 이해하지 못했습니다. 아래 항목 중 하나를 선택하거나 원하는 내용을 조금 더 자세히 알려주세요.",
                    )
                    trace.update(
                        output=self._trace_output(response),
                        metadata={
                            **clarification_trace_meta,
                            **self._clarification_resolution_trace_meta(resolution),
                            "clarification_reask": True,
                        },
                    )
                    return response

                if resolution.decision == ClarificationDecision.RESOLVED:
                    claimed = self.pending_clarifications.claim(conversation_key)
                    if claimed is None:
                        response = self._expired_clarification_response()
                        trace.update(
                            output=self._trace_output(response),
                            metadata={
                                **clarification_trace_meta,
                                **self._clarification_resolution_trace_meta(resolution),
                                "clarification_claimed": False,
                            },
                        )
                        return response

                    selected = next(
                        (
                            option
                            for option in claimed.options
                            if option.id == resolution.selected_option_id
                        ),
                        None,
                    )
                    arguments = dict(claimed.base_arguments)
                    if selected is not None:
                        arguments.update(selected.arguments_patch)
                    if claimed.clarification_type == ClarificationType.ROUTE_DOMAIN.value:
                        selected_domain_name = (
                            (selected.arguments_patch or {}).get("selected_domain")
                            if selected is not None
                            else None
                        ) or resolution.arguments_patch.get("selected_domain")
                        try:
                            selected_domain = (
                                AgentDomain(str(selected_domain_name))
                                if selected_domain_name
                                else None
                            )
                        except Exception:
                            selected_domain = None
                        if selected_domain is None:
                            response = self._pending_clarification_response(
                                claimed,
                                message="어느 종류의 목록인지 조금만 더 구체적으로 말씀해 주세요.",
                            )
                            trace.update(
                                output=self._trace_output(response),
                                metadata={
                                    **self._clarification_trace_meta(claimed),
                                    **self._clarification_resolution_trace_meta(
                                        resolution
                                    ),
                                    "clarification_reask": True,
                                    "route_domain_unresolved": True,
                                },
                            )
                            return response
                        self.active_domains[conversation_key] = selected_domain
                        agent = self.domain_agents.get(selected_domain)
                        if agent is None:
                            response = self._unsupported_domain_response(selected_domain)
                        else:
                            response = await agent.run(
                                user_id=user_id,
                                user_message=claimed.original_message,
                                access_token=access_token,
                                thread_id=conversation_key,
                            )
                            response = self._capture_pending_action(
                                conversation_key=conversation_key,
                                response=response,
                                domain=selected_domain,
                            )
                            response = self._capture_pending_clarification(
                                conversation_key=conversation_key,
                                response=response,
                                domain=selected_domain,
                            )
                        trace.update(
                            output=self._trace_output(response),
                            metadata={
                                **self._clarification_trace_meta(claimed),
                                **self._clarification_resolution_trace_meta(
                                    resolution,
                                    selected=selected,
                                ),
                                "clarification_claimed": True,
                                "resolved_domain": selected_domain.value,
                            },
                        )
                        return response
                    if (
                        claimed.domain == AgentDomain.SALES
                        and claimed.allow_free_text
                        and claimed.expected_slot
                    ):
                        try:
                            from app.agent.domains.sales.clarification_answer_resolver import (
                                SalesClarificationAnswerResolver,
                            )

                            sales_llm = getattr(self.sales_agent, "llm", None)
                            arguments.update(
                                await SalesClarificationAnswerResolver(sales_llm).resolve(
                                    expected_slot=claimed.expected_slot,
                                    user_message=user_message,
                                    planning_context=claimed.slot_metadata,
                                    base_arguments=arguments,
                                )
                            )
                        except Exception as error:
                            print("[Sales Clarification Answer Resolver Error]", repr(error))
                    arguments.update(resolution.arguments_patch)
                    clarified_message = (
                        f"원래 질문: {claimed.original_message}\n"
                        f"사용자의 추가 답변: {user_message}\n"
                        f"선택된 의미: {selected.label if selected else user_message}\n"
                        f"현재까지 확정된 조건: {json.dumps(arguments, ensure_ascii=False, default=str)}\n\n"
                        "중요: 현재까지 확정된 조건이 실행 최소조건을 만족하면 추가 질문하지 말고 바로 실행하세요. "
                        "이미 date_field가 있으면 날짜/마감 기준은 확정된 것입니다."
                    )
                    self.active_domains[conversation_key] = claimed.domain
                    agent = self.domain_agents.get(claimed.domain)
                    if agent is None:
                        response = self._unsupported_domain_response(claimed.domain)
                    else:
                        with trace_step(
                            name="clarification-reentry",
                            input_data={
                                "original_message": claimed.original_message,
                                "answer": user_message,
                            },
                            metadata={
                                "component": "clarification-reentry",
                                "thread_id": conversation_key,
                                "domain": claimed.domain.value,
                                "target_tool": claimed.target_tool,
                                **self._clarification_trace_meta(claimed),
                                **self._clarification_resolution_trace_meta(
                                    resolution,
                                    selected=selected,
                                ),
                                "argument_keys": sorted(arguments.keys()),
                                "arguments": arguments,
                                "execution_path": (
                                    "sales_graph"
                                    if claimed.domain == AgentDomain.SALES
                                    else "direct_tool"
                                ),
                            },
                            tags=["clarification", "reentry"],
                        ) as reentry_trace:
                            if claimed.domain == AgentDomain.SALES:
                                if hasattr(agent, "set_clarification_context"):
                                    agent.set_clarification_context(
                                        conversation_key,
                                        {
                                            "original_message": claimed.original_message,
                                            "answer": user_message,
                                            "selected_label": selected.label if selected else user_message,
                                            "expected_slot": claimed.expected_slot,
                                            "target_tool": claimed.target_tool,
                                            "arguments": arguments,
                                        },
                                    )
                                response = await agent.run(
                                    user_id=user_id,
                                    user_message=claimed.original_message,
                                    access_token=access_token,
                                    thread_id=conversation_key,
                                )
                            else:
                                response = await agent.execute_clarified_request(
                                    user_id=user_id,
                                    access_token=access_token,
                                    target_tool=claimed.target_tool,
                                    arguments=arguments,
                                )
                                if not response.get("success"):
                                    response = await agent.run(
                                        user_id=user_id,
                                        user_message=clarified_message,
                                        access_token=access_token,
                                        thread_id=conversation_key,
                                    )
                            reentry_trace.update(output=self._trace_output(response))
                        response = self._annotate_clarified_response(
                            response=response,
                            original_message=claimed.original_message,
                            selected_label=selected.label if selected else user_message,
                            target_tool=claimed.target_tool,
                        )
                        response = self._capture_pending_action(
                            conversation_key=conversation_key,
                            response=response,
                            domain=claimed.domain,
                        )
                        response = self._capture_pending_clarification(
                            conversation_key=conversation_key,
                            response=response,
                            domain=claimed.domain,
                        )
                    trace.update(
                        output=self._trace_output(response),
                        metadata={
                            **self._clarification_trace_meta(claimed),
                            **self._clarification_resolution_trace_meta(
                                resolution,
                                selected=selected,
                            ),
                            "clarification_claimed": True,
                        },
                    )
                    return response

                if resolution.decision == ClarificationDecision.NEW_REQUEST:
                    self.pending_clarifications.cancel(conversation_key)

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

            try:
                route_assessment = await self._validate_route(
                    user_message=user_message,
                    route_decision=decision,
                    active_domain=active_domain,
                )
            except Exception as error:
                print("[Route Validation Error]", repr(error))
                route_assessment = RouteAssessment(
                    selected_domain=decision.domain,
                    candidates=[
                        DomainCandidateScore(
                            domain=decision.domain,
                            router_confidence=decision.confidence,
                            validator_confidence=decision.confidence,
                            combined_confidence=decision.confidence,
                            reason=decision.reason,
                        )
                    ],
                    ambiguity_level="low",
                    needs_clarification=False,
                    clarification_reason=None,
                    confidence_margin=decision.confidence,
                )

            if route_assessment.needs_clarification:
                response = await self._build_route_clarification_response(
                    user_message=user_message,
                    assessment=route_assessment,
                )
                response = self._capture_pending_clarification(
                    conversation_key=conversation_key,
                    response=response,
                    domain=AgentDomain.GENERAL,
                )
                trace.update(
                    output=self._trace_output(response),
                    metadata={
                        "route_source": decision.source.value,
                        "route_confidence": decision.confidence,
                        "route_validation_clarification": True,
                        "route_ambiguity_level": route_assessment.ambiguity_level,
                        "route_confidence_margin": route_assessment.confidence_margin,
                        **self._route_assessment_trace_meta(route_assessment),
                        **self._trace_response_metadata(response),
                    },
                )
                return response

            final_domain = route_assessment.selected_domain or decision.domain
            self.active_domains[conversation_key] = final_domain
            trace.update(
                metadata={
                    "route_domain": final_domain.value,
                    "route_source": decision.source.value,
                    "route_confidence": decision.confidence,
                    "route_reason": decision.reason,
                    "route_confidence_margin": route_assessment.confidence_margin,
                    "fallback": final_domain not in self.domain_agents,
                    **self._route_assessment_trace_meta(route_assessment),
                }
            )

            agent = self.domain_agents.get(final_domain)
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
                    domain=final_domain,
                )
                response = self._capture_pending_clarification(
                    conversation_key=conversation_key,
                    response=response,
                    domain=final_domain,
                )
            else:
                response = self._unsupported_domain_response(final_domain)

            trace.update(
                output=self._trace_output(response),
                metadata=self._trace_response_metadata(response),
            )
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

    async def _validate_route(
        self,
        *,
        user_message: str,
        route_decision: RouteDecision,
        active_domain: AgentDomain | None,
    ) -> RouteAssessment:
        return await self.route_validator.assess(
            user_message=user_message,
            router_decision=route_decision,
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

    async def _resolve_clarification(
        self,
        user_message: str,
        pending: PendingClarification,
    ):
        if self.clarification_resolver is None:
            from app.agent.clarification.resolver import ClarificationResolver

            self.clarification_resolver = ClarificationResolver()
        return await self.clarification_resolver.resolve(
            user_message=user_message,
            pending=pending,
        )

    async def _resolve_sales_free_text_clarification(
        self,
        *,
        user_message: str,
        pending: PendingClarification,
        base_arguments: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            from app.agent.domains.sales.clarification_answer_resolver import (
                SalesClarificationAnswerResolver,
            )

            sales_llm = getattr(self.sales_agent, "llm", None)
            return await SalesClarificationAnswerResolver(sales_llm).resolve(
                expected_slot=pending.expected_slot,
                user_message=user_message,
                planning_context=pending.slot_metadata,
                base_arguments=base_arguments,
            )
        except Exception as error:
            print("[Sales Clarification Answer Resolver Error]", repr(error))
            return {}

    @staticmethod
    def _looks_like_new_request_during_clarification(
        *,
        user_message: str,
        pending: PendingClarification,
    ) -> bool:
        if pending.domain != AgentDomain.SALES:
            return False

        normalized = "".join(str(user_message or "").split()).casefold()
        if len(normalized) < 12:
            return False

        option_labels = {
            "".join(str(option.label or "").split()).casefold()
            for option in pending.options
        }
        option_ids = {
            "".join(str(option.id or "").split()).casefold()
            for option in pending.options
        }
        if normalized in option_labels or normalized in option_ids:
            return False

        has_sales_subject = any(
            token in normalized
            for token in ("사업", "프로젝트", "과제", "project")
        )
        has_request_action = any(
            token in normalized
            for token in (
                "보여",
                "알려",
                "조회",
                "찾아",
                "정리",
                "뽑아",
                "제출",
                "예정",
                "순",
                "top",
            )
        )
        return has_sales_subject and has_request_action

    async def _build_route_clarification_response(
        self,
        *,
        user_message: str,
        assessment: RouteAssessment,
    ) -> dict:
        question = await self.route_clarification_builder.build(
            user_message=user_message,
            candidates=assessment.candidates,
        )
        options = self.route_clarification_builder.build_options(assessment.candidates)
        return {
            "success": True,
            "payload": {
                "type": "clarification_required",
                "title": "추가 정보가 필요합니다.",
                "message": question.question,
                "data": {
                    "pending_clarification": {
                        "clarification_type": ClarificationType.ROUTE_DOMAIN.value,
                        "original_message": user_message,
                        "target_tool": "route_domain",
                        "base_arguments": {},
                        "question": question.question,
                        "options": [option.model_dump() for option in options],
                        "allow_free_text": True,
                        "expected_slot": "route_domain",
                        "missing_information": ["route_domain"],
                        "slot_metadata": {
                            "name": "route_domain",
                            "description": "요청을 어떤 도메인으로 처리할지",
                            "examples": [option.label for option in options],
                        },
                        "confidence_meta": {
                            "ambiguity_level": assessment.ambiguity_level,
                            "confidence_margin": assessment.confidence_margin,
                        },
                        "route_candidates": [
                            candidate.model_dump()
                            for candidate in assessment.candidates
                        ],
                    }
                },
            },
            "error": None,
        }

    def _capture_pending_clarification(
        self,
        conversation_key: str,
        response: dict,
        domain: AgentDomain,
    ) -> dict:
        if not isinstance(response, dict):
            return response
        payload = response.get("payload")
        if not isinstance(payload, dict) or payload.get("type") != "clarification_required":
            return response
        data = payload.get("data")
        if not isinstance(data, dict):
            return response
        prepared = data.get("pending_clarification")
        if not isinstance(prepared, dict):
            return response

        try:
            options = [
                ClarificationOption.model_validate(option)
                for option in prepared.get("options", [])
            ]
            now = datetime.now(timezone.utc)
            pending = PendingClarification(
                clarification_id=str(uuid.uuid4()),
                domain=domain,
                original_message=str(prepared["original_message"]),
                target_tool=str(prepared["target_tool"]),
                base_arguments=dict(prepared.get("base_arguments") or {}),
                question=str(prepared["question"]),
                options=options,
                allow_free_text=bool(prepared.get("allow_free_text", True)),
                clarification_type=(
                    str(prepared.get("clarification_type"))
                    if prepared.get("clarification_type") is not None
                    else None
                ),
                expected_slot=(
                    str(prepared.get("expected_slot"))
                    if prepared.get("expected_slot") is not None
                    else None
                ),
                missing_information=list(prepared.get("missing_information") or []),
                slot_metadata=dict(prepared.get("slot_metadata") or {}),
                confidence_meta=dict(prepared.get("confidence_meta") or {}),
                route_candidates=list(prepared.get("route_candidates") or []),
                created_at=now,
                expires_at=now + timedelta(seconds=self._clarification_ttl_seconds()),
            )
        except Exception as error:
            print("[Pending Clarification Capture Error]", repr(error))
            print("[Pending Clarification Prepared]", json.dumps(prepared, ensure_ascii=False, default=str))
            return response

        self.pending_clarifications.put(conversation_key, pending)
        return self._pending_clarification_response(pending)

    @staticmethod
    def _annotate_clarified_response(
        response: dict,
        original_message: str,
        selected_label: str,
        target_tool: str,
    ) -> dict:
        if not isinstance(response, dict):
            return response

        payload = response.get("payload")
        if not isinstance(payload, dict):
            return response

        selected_text = str(selected_label or "").strip()
        original_text = str(original_message or "").strip()
        if not selected_text:
            return response

        annotated = copy.deepcopy(response)
        payload = annotated.get("payload") or {}
        existing_message = str(payload.get("message") or "").strip()

        if payload.get("type") == "clarification_required":
            return response

        if str(payload.get("type") or "").startswith("sales_"):
            return response

        if target_tool == "get_sales_summary" and payload.get("type") == "sales_summary":
            payload["title"] = f"{selected_text} 기준 영업 현황 요약"
            prefix = (
                f"'{original_text}' 요청에서 '{selected_text}' 기준을 선택해 조회한 결과입니다. "
                "아래 수치는 해당 기준으로 집계된 영업 현황입니다."
            )
        else:
            prefix = (
                f"'{original_text}' 요청에서 '{selected_text}' 기준을 반영한 결과입니다."
            )

        payload["message"] = (
            f"{prefix}\n\n{existing_message}" if existing_message else prefix
        )
        annotated["payload"] = payload
        return annotated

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

        output = {
            "success": response.get("success"),
            "payload_type": payload.get("type"),
            "has_error": bool(response.get("error")),
        }
        if payload.get("type") == "clarification_required":
            data = payload.get("data")
            if isinstance(data, dict):
                options = data.get("options")
                if isinstance(options, list):
                    output["clarification_option_count"] = len(options)
                    output["clarification_option_labels"] = [
                        option.get("label")
                        for option in options
                        if isinstance(option, dict) and option.get("label")
                    ]
                output["clarification_type"] = data.get("clarification_type")
                output["expected_slot"] = data.get("expected_slot")
                confidence_meta = data.get("confidence_meta")
                if isinstance(confidence_meta, dict):
                    project_reference = confidence_meta.get("project_reference")
                    if isinstance(project_reference, dict):
                        output["project_reference_mode"] = project_reference.get(
                            "reference_mode"
                        )
                        output["project_reference_phrase"] = project_reference.get(
                            "raw_project_phrase"
                        )
        return output

    @staticmethod
    def _trace_response_metadata(response: Any) -> dict[str, Any]:
        if not isinstance(response, dict):
            return {}
        payload = response.get("payload")
        if not isinstance(payload, dict) or payload.get("type") != "clarification_required":
            return {}
        data = payload.get("data")
        if not isinstance(data, dict):
            return {}
        options = data.get("options")
        option_ids: list[str] = []
        option_labels: list[str] = []
        if isinstance(options, list):
            for option in options:
                if not isinstance(option, dict):
                    continue
                option_id = option.get("id")
                option_label = option.get("label")
                if option_id:
                    option_ids.append(str(option_id))
                if option_label:
                    option_labels.append(str(option_label))
        return {
            "response_clarification_type": data.get("clarification_type"),
            "response_expected_slot": data.get("expected_slot"),
            "response_allow_free_text": data.get("allow_free_text"),
            "response_missing_information": data.get("missing_information"),
            "response_option_count": len(option_ids),
            "response_option_ids": option_ids,
            "response_option_labels": option_labels,
            "response_confidence_meta": data.get("confidence_meta"),
            "response_route_candidates": data.get("route_candidates"),
            "response_project_reference": (
                data.get("confidence_meta", {}).get("project_reference")
                if isinstance(data.get("confidence_meta"), dict)
                else None
            ),
            "response_project_resolver": (
                data.get("confidence_meta", {}).get("resolver")
                if isinstance(data.get("confidence_meta"), dict)
                else None
            ),
        }

    @staticmethod
    def _route_assessment_trace_meta(
        assessment: RouteAssessment,
    ) -> dict[str, Any]:
        candidates = list(assessment.candidates or [])
        if not candidates:
            return {
                "route_candidate_domains": [],
                "route_combined_scores": {},
                "route_validator_scores": {},
                "route_router_scores": {},
                "route_top_domain": None,
                "route_second_domain": None,
                "route_clarification_reason": assessment.clarification_reason,
            }

        top = candidates[0]
        second = candidates[1] if len(candidates) > 1 else None
        return {
            "route_candidate_domains": [candidate.domain.value for candidate in candidates],
            "route_router_scores": {
                candidate.domain.value: candidate.router_confidence
                for candidate in candidates
            },
            "route_validator_scores": {
                candidate.domain.value: candidate.validator_confidence
                for candidate in candidates
            },
            "route_combined_scores": {
                candidate.domain.value: candidate.combined_confidence
                for candidate in candidates
            },
            "route_candidate_reasons": {
                candidate.domain.value: candidate.reason for candidate in candidates
            },
            "route_top_domain": top.domain.value,
            "route_top_score": top.combined_confidence,
            "route_second_domain": second.domain.value if second else None,
            "route_second_score": second.combined_confidence if second else None,
            "route_clarification_reason": assessment.clarification_reason,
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
    def _clarification_ttl_seconds() -> int:
        try:
            return max(30, int(os.getenv("CLARIFICATION_TTL_SECONDS", "600")))
        except ValueError:
            return 600

    @staticmethod
    def _clarification_trace_meta(
        pending: PendingClarification,
    ) -> dict[str, Any]:
        return {
            "clarification_id": pending.clarification_id,
            "clarification_domain": pending.domain.value,
            "clarification_type": pending.clarification_type,
            "clarification_target_tool": pending.target_tool,
            "clarification_expected_slot": pending.expected_slot,
            "clarification_missing_information": pending.missing_information,
            "clarification_allow_free_text": pending.allow_free_text,
            "clarification_option_count": len(pending.options),
            "clarification_option_ids": [option.id for option in pending.options],
            "clarification_option_labels": [
                option.label for option in pending.options
            ],
            "clarification_route_candidate_count": len(pending.route_candidates),
            "clarification_route_candidates": pending.route_candidates,
            "clarification_confidence_meta": pending.confidence_meta,
            "clarification_slot_metadata": pending.slot_metadata,
            "clarification_attempts": pending.attempts,
        }

    @staticmethod
    def _clarification_resolution_trace_meta(
        resolution: Any,
        selected: ClarificationOption | None = None,
    ) -> dict[str, Any]:
        metadata = {
            "clarification_resolution_decision": getattr(
                getattr(resolution, "decision", None),
                "value",
                getattr(resolution, "decision", None),
            ),
            "clarification_resolution_confidence": getattr(
                resolution,
                "confidence",
                None,
            ),
            "clarification_resolution_reason": getattr(resolution, "reason", None),
            "clarification_selected_option_id": getattr(
                resolution,
                "selected_option_id",
                None,
            ),
            "clarification_arguments_patch": getattr(
                resolution,
                "arguments_patch",
                {},
            ),
        }
        if selected is not None:
            metadata["clarification_selected_option_label"] = selected.label
        return metadata

    @staticmethod
    def _pending_clarification_response(
        pending: PendingClarification,
        message: str | None = None,
    ) -> dict:
        return {
            "success": True,
            "payload": {
                "type": "clarification_required",
                "title": "추가 정보가 필요합니다",
                "message": message or pending.question,
                "data": {
                    "clarification_id": pending.clarification_id,
                    "expires_at": (
                        pending.expires_at.isoformat()
                        if pending.expires_at is not None
                        else None
                    ),
                    "allow_free_text": pending.allow_free_text,
                    "clarification_type": pending.clarification_type,
                    "expected_slot": pending.expected_slot,
                    "missing_information": pending.missing_information,
                    "slot_metadata": pending.slot_metadata,
                    "confidence_meta": pending.confidence_meta,
                    "route_candidates": pending.route_candidates,
                    "options": [
                        {
                            "id": option.id,
                            "label": option.label,
                            "description": option.description,
                        }
                        for option in pending.options
                    ],
                },
            },
            "error": None,
        }

    @staticmethod
    def _cancelled_clarification_response() -> dict:
        return {
            "success": True,
            "payload": {
                "type": "text",
                "title": None,
                "message": "추가 질문을 취소했습니다. 새로운 요청을 말씀해 주세요.",
                "data": {},
            },
            "error": None,
        }

    @staticmethod
    def _expired_clarification_response() -> dict:
        return {
            "success": False,
            "payload": {
                "type": "text",
                "title": None,
                "message": "추가 질문의 대기 시간이 만료되었습니다. 요청을 다시 말씀해 주세요.",
                "data": {},
            },
            "error": "pending_clarification_expired",
        }

    @staticmethod
    def _clarification_unavailable_response() -> dict:
        return {
            "success": False,
            "payload": {
                "type": "error",
                "title": "추가 질문 처리 오류",
                "message": "답변을 해석하지 못했습니다. 요청을 다시 말씀해 주세요.",
                "data": {},
            },
            "error": "clarification_unavailable",
        }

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
