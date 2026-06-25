import json
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import ToolMessage
from langgraph.prebuilt import create_react_agent

from app.agent.domains.sales.tool_router import (
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
    SalesToolRouter,
)
from app.observability.langfuse_tracing import get_langchain_config, trace_step


@dataclass
class SalesGraphState:
    user_message: str
    thread_id: str
    planning_context: dict[str, Any]
    tools: list[object]
    decision: SalesExecutionPlan | None = None
    selected_tools: list[object] = field(default_factory=list)
    execution_mode: str | None = None
    query_spec: dict[str, Any] = field(default_factory=dict)
    lookup_spec: dict[str, Any] = field(default_factory=dict)
    group_spec: dict[str, Any] = field(default_factory=dict)
    raw_result: dict[str, Any] | None = None
    aggregated_result: dict[str, Any] | None = None
    response_message: str | None = None
    final_response: dict[str, Any] | None = None


class SalesGraphRunner:
    def __init__(
        self,
        *,
        llm: Any,
        tool_router: SalesToolRouter,
        checkpointer: Any,
        prompt: str,
        domain_name: str = "sales",
    ):
        self.llm = llm
        self.tool_router = tool_router
        self.checkpointer = checkpointer
        self.prompt = prompt
        self.domain_name = domain_name
        self.last_query_context: dict[str, Any] | None = None

    async def run(
        self,
        *,
        user_message: str,
        thread_id: str,
        planning_context: dict[str, Any],
        tools: list[object],
    ) -> dict[str, Any]:
        state = await self.ingest_context(
            user_message=user_message,
            thread_id=thread_id,
            planning_context=planning_context,
            tools=tools,
        )
        state = await self.plan_sales_query(state)
        state = await self.merge_previous_scope(state)
        early = await self.check_plan_result(state)
        if early is not None:
            return early
        state = await self.select_execution_target(state)
        state = await self.normalize_query_scope(state)
        state = await self.normalize_summary_scope(state)
        state = await self.normalize_group_scope(state)
        state = await self.build_project_lookup_spec(state)
        state = await self.build_query_spec(state)
        state = await self.execute_plan(state)
        state = await self.resolve_project_lookup_result(state)
        state = await self.aggregate_result(state)
        state = await self.build_response_message(state)
        return await self.finalize_response(state)

    async def ingest_context(
        self,
        *,
        user_message: str,
        thread_id: str,
        planning_context: dict[str, Any],
        tools: list[object],
    ) -> SalesGraphState:
        with trace_step(
            name="sales-ingest-context",
            input_data={"message": user_message},
            metadata={
                "component": "sales-graph",
                "thread_id": thread_id,
                "tool_count": len(tools),
                "available_column_count": len(planning_context.get("available_columns", [])),
            },
            tags=["sales", "graph"],
        ) as trace:
            state = SalesGraphState(
                user_message=user_message,
                thread_id=thread_id,
                planning_context=planning_context,
                tools=tools,
            )
            trace.update(
                output={
                    "success": True,
                    "tool_count": len(tools),
                    "available_column_count": len(
                        planning_context.get("available_columns", [])
                    ),
                }
            )
            return state

    async def plan_sales_query(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-plan",
            input_data={"message": state.user_message},
            metadata={
                "component": "sales-planner",
                "thread_id": state.thread_id,
            },
            tags=["sales", "planner"],
        ) as trace:
            decision = await self.tool_router.route(
                state.user_message,
                state.planning_context,
            )
            trace.update(
                output={
                    "status": decision.status.value,
                    "tool_name": decision.tool_name.value if decision.tool_name else None,
                    "intent": decision.intent.value if decision.intent else None,
                    "response_mode": decision.response_mode.value if decision.response_mode else None,
                    "reason": decision.reason,
                    "confidence": decision.confidence,
                    "arguments": decision.arguments,
                }
            )
            print(
                "[Sales Tool Router]",
                decision.tool_name.value if decision.tool_name else None,
                decision.confidence,
                decision.reason,
            )
        state.decision = decision
        return state

    async def check_plan_result(self, state: SalesGraphState) -> dict[str, Any] | None:
        decision = state.decision
        with trace_step(
            name="sales-check-plan",
            metadata={
                "component": "sales-graph-branch",
                "thread_id": state.thread_id,
                "status": decision.status.value if decision else None,
                "reason": decision.reason if decision else None,
            },
            tags=["sales", "graph"],
        ):
            if decision is not None and decision.status == SalesPlanStatus.NEEDS_CLARIFICATION:
                return self._clarification_response(state.user_message, decision)

            if decision is not None and decision.status == SalesPlanStatus.UNSUPPORTED:
                return {
                    "success": False,
                    "payload": {
                        "type": "text",
                        "title": "현재 처리하기 어려운 요청",
                        "message": decision.reason,
                        "data": {},
                    },
                    "error": "unsupported_sales_request",
                }
        return None

    async def merge_previous_scope(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        previous = state.planning_context.get("previous_query_context") or {}
        previous_arguments = dict(previous.get("arguments") or {})
        should_merge = bool(
            decision
            and decision.continue_previous_scope
            and previous_arguments
        )
        with trace_step(
            name="sales-merge-previous-scope",
            metadata={
                "component": "sales-followup-scope",
                "thread_id": state.thread_id,
                "continue_previous_scope": (
                    decision.continue_previous_scope if decision else False
                ),
                "previous_filter_keys": sorted(previous_arguments.keys()),
                "new_filter_keys": sorted((decision.arguments or {}).keys()) if decision else [],
                "merged": should_merge,
            },
            tags=["sales", "graph", "followup-scope"],
        ) as trace:
            if should_merge and decision is not None:
                merged = {**previous_arguments, **dict(decision.arguments or {})}
                decision.arguments = merged
                state.decision = decision
                trace.update(output={"merged_arguments": merged})
        return state

    async def select_execution_target(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        selected_tools = self._select_tools(state.tools, decision)
        execution_mode = self._execution_mode_for(decision, selected_tools)
        with trace_step(
            name="sales-select-execution",
            metadata={
                "component": "sales-graph-selection",
                "thread_id": state.thread_id,
                "selected_tool_names": [getattr(tool, "name", None) for tool in selected_tools],
                "execution_mode": execution_mode,
                "selection_reason": decision.reason if decision else None,
            },
            tags=["sales", "graph"],
        ):
            state.selected_tools = selected_tools
            state.execution_mode = execution_mode
        return state

    async def normalize_query_scope(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        arguments = dict(decision.arguments or {}) if decision else {}
        if decision is None or decision.tool_name != SalesToolName.QUERY:
            return state

        normalized_arguments = self._normalize_query_arguments(arguments)
        with trace_step(
            name="sales-normalize-query-scope",
            metadata={
                "component": "sales-query-scope",
                "thread_id": state.thread_id,
                "tool_name": decision.tool_name.value,
                "normalized_keys": sorted(normalized_arguments.keys()),
            },
            tags=["sales", "graph", "query-scope"],
        ) as trace:
            decision.arguments = normalized_arguments
            state.decision = decision
            trace.update(output={"arguments": normalized_arguments})
        return state

    async def normalize_summary_scope(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        arguments = dict(decision.arguments or {}) if decision else {}
        if (
            decision is not None
            and decision.tool_name in {SalesToolName.SUMMARY, SalesToolName.GROUP_SUMMARY}
        ):
            allowed_keys = {
                "sales_stage",
                "contract_status",
                "collection_status",
                "inspection_status",
                "owner_name",
                "department",
                "priority",
                "date_field",
                "date_from",
                "date_to",
                "period",
                "within_days",
                "business_amount_min",
                "business_amount_max",
                "group_by",
                "group_date_field",
            }
            normalized_arguments = {
                key: value
                for key, value in arguments.items()
                if key in allowed_keys and value not in (None, "", [])
            }
        else:
            normalized_arguments = arguments

        with trace_step(
            name="sales-normalize-summary-scope",
            metadata={
                "component": "sales-summary-scope",
                "thread_id": state.thread_id,
                "tool_name": decision.tool_name.value if decision and decision.tool_name else None,
                "normalized_keys": sorted(normalized_arguments.keys()),
            },
            tags=["sales", "graph", "summary-scope"],
        ) as trace:
            if decision is not None:
                decision.arguments = normalized_arguments
                state.decision = decision
            trace.update(output={"arguments": normalized_arguments})
        return state

    async def normalize_group_scope(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        arguments = dict(decision.arguments or {}) if decision else {}
        if decision is None or decision.tool_name != SalesToolName.GROUP_SUMMARY:
            return state

        normalized_arguments = self._normalize_group_arguments(arguments)
        with trace_step(
            name="sales-normalize-group-scope",
            metadata={
                "component": "sales-group-scope",
                "thread_id": state.thread_id,
                "tool_name": decision.tool_name.value,
                "group_by": normalized_arguments.get("group_by"),
                "group_date_field": normalized_arguments.get("group_date_field"),
            },
            tags=["sales", "graph", "group-scope"],
        ) as trace:
            decision.arguments = normalized_arguments
            state.decision = decision
            state.group_spec = {
                "group_by": normalized_arguments.get("group_by"),
                "group_date_field": normalized_arguments.get("group_date_field"),
            }
            trace.update(output={"arguments": normalized_arguments})
        return state

    async def build_query_spec(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        arguments = dict(decision.arguments or {}) if decision else {}
        query_spec = {
            "tool_name": decision.tool_name.value if decision and decision.tool_name else None,
            "intent": decision.intent.value if decision and decision.intent else None,
            "response_mode": (
                decision.response_mode.value if decision and decision.response_mode else None
            ),
            "arguments": arguments,
            "has_keyword": bool(arguments.get("keyword")),
            "filter_keys": sorted(
                key
                for key, value in arguments.items()
                if key not in {"keyword", "group_by", "group_date_field"} and value not in (None, "", [])
            ),
            "group_keys": sorted(
                key
                for key, value in arguments.items()
                if key in {"group_by", "group_date_field"} and value not in (None, "", [])
            ),
        }
        with trace_step(
            name="sales-build-query-spec",
            metadata={
                "component": "sales-query-spec",
                "thread_id": state.thread_id,
                "query_mode": query_spec["response_mode"],
                "tool_name": query_spec["tool_name"],
                "has_keyword": query_spec["has_keyword"],
                "filter_keys": query_spec["filter_keys"],
                "group_keys": query_spec["group_keys"],
            },
            tags=["sales", "graph", "query-spec"],
        ) as trace:
            trace.update(output=query_spec)
            state.query_spec = query_spec
        return state

    async def build_project_lookup_spec(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        if decision is None or decision.tool_name != SalesToolName.PROJECT_LOOKUP:
            return state
        arguments = dict(decision.arguments or {})
        lookup_spec = {
            "project_name": arguments.get("project_name"),
            "project_id": arguments.get("project_id"),
            "requested_fields": list(arguments.get("requested_fields") or []),
            "candidate_limit": arguments.get("candidate_limit", 5),
        }
        with trace_step(
            name="sales-build-project-lookup-spec",
            input_data={"message": state.user_message},
            metadata={
                "component": "sales-project-lookup-spec",
                "thread_id": state.thread_id,
                "project_name": lookup_spec["project_name"],
                "project_id": lookup_spec["project_id"],
                "requested_fields": lookup_spec["requested_fields"],
            },
            tags=["sales", "project-lookup", "entity-resolution"],
        ) as trace:
            trace.update(output=lookup_spec)
            state.lookup_spec = lookup_spec
        return state

    async def execute_plan(self, state: SalesGraphState) -> SalesGraphState:
        if state.execution_mode == "direct_project_lookup":
            state.raw_result = await self.execute_project_lookup(state)
            return state

        if state.execution_mode == "direct_query_engine":
            state.raw_result = await self.execute_query_engine(state)
            return state

        if state.execution_mode == "direct_summary_engine":
            state.raw_result = await self.execute_summary_engine(state)
            return state

        if state.execution_mode == "direct_group_engine":
            state.raw_result = await self.execute_group_engine(state)
            return state

        if state.execution_mode == "direct_tool":
            state.raw_result = await self._execute_direct_tool(state)
            return state

        state.raw_result = await self._execute_react_agent(state)
        return state

    async def execute_project_lookup(self, state: SalesGraphState) -> dict[str, Any]:
        tool = self._find_selected_tool(state, "resolve_sales_project")
        if tool is None:
            return await self._execute_direct_tool(state)
        with trace_step(
            name="sales-resolve-project-entity",
            input_data=state.lookup_spec,
            metadata={
                "component": "sales-project-entity-resolution",
                "thread_id": state.thread_id,
                "requested_fields": state.lookup_spec.get("requested_fields", []),
            },
            tags=["sales", "project-lookup", "entity-resolution"],
        ) as trace:
            result = self._coerce_tool_response(await tool.ainvoke(state.lookup_spec))
            trace.update(
                output={
                    "status": result.get("status"),
                    "match_type": result.get("match_type"),
                    "candidate_count": len(result.get("candidates") or []),
                    "matched_project_id": (result.get("project") or {}).get("project_id"),
                }
            )
            return result

    async def resolve_project_lookup_result(self, state: SalesGraphState) -> SalesGraphState:
        if state.execution_mode != "direct_project_lookup":
            return state
        result = state.raw_result or {}
        status = result.get("status")
        candidates = result.get("candidates") or []
        requested_fields = list(result.get("requested_fields") or [])
        with trace_step(
            name="sales-check-project-match",
            metadata={
                "component": "sales-project-match-branch",
                "thread_id": state.thread_id,
                "status": status,
                "match_type": result.get("match_type"),
                "candidate_count": len(candidates),
                "requested_fields": requested_fields,
            },
            tags=["sales", "project-lookup", "graph-branch"],
        ) as trace:
            if status == "matched" and isinstance(result.get("project"), dict):
                project = dict(result["project"])
                project["highlight_fields"] = requested_fields
                labels = [self._lookup_field_label(field) for field in requested_fields]
                field_text = "과 ".join(labels) if labels else "상세 정보"
                state.raw_result = {
                    "success": True,
                    "payload": {
                        "type": "sales_project_detail",
                        "title": project.get("project_name") or "사업 상세 정보",
                        "message": f"{project.get('project_name') or '해당 사업'}의 {field_text}은 다음과 같습니다.",
                        "data": {
                            "found": True,
                            "project": project,
                            "requested_fields": requested_fields,
                            "match_type": result.get("match_type"),
                        },
                    },
                    "error": None,
                }
                trace.update(output={"branch": "matched", "project_id": project.get("project_id")})
                return state

            if candidates:
                options = [
                    {
                        "id": f"project_{index}",
                        "label": str(candidate.get("project_name") or candidate.get("project_id")),
                        "description": " · ".join(
                            str(value)
                            for value in (candidate.get("customer_name"), candidate.get("owner_name"))
                            if value
                        ) or None,
                        "arguments_patch": {
                            "project_id": candidate.get("project_id"),
                            "project_name": candidate.get("project_name"),
                        },
                    }
                    for index, candidate in enumerate(candidates[:5], start=1)
                ]
                state.raw_result = {
                    "success": True,
                    "payload": {
                        "type": "clarification_required",
                        "title": "사업을 확인해 주세요",
                        "message": f"'{result.get('query')}'와 정확히 일치하는 사업을 하나로 정하지 못했습니다. 찾으시는 사업을 선택해 주세요.",
                        "data": {
                            "pending_clarification": {
                                "original_message": state.user_message,
                                "target_tool": SalesToolName.PROJECT_LOOKUP.value,
                                "base_arguments": state.lookup_spec,
                                "question": "어떤 사업을 말씀하신 건가요?",
                                "options": options,
                                "allow_free_text": True,
                            },
                            "missing_information": ["project_name"],
                            "confidence": state.decision.confidence if state.decision else 0.0,
                        },
                    },
                    "error": None,
                }
                trace.update(output={"branch": "clarification", "option_count": len(options)})
                return state

            state.raw_result = {
                "success": True,
                "payload": {
                    "type": "sales_project_detail",
                    "title": "사업 검색 결과",
                    "message": f"'{result.get('query')}'와 일치하거나 유사한 사업을 찾지 못했습니다.",
                    "data": {"found": False, "project": None, "requested_fields": requested_fields},
                },
                "error": None,
            }
            trace.update(output={"branch": "not_found"})
        return state

    async def execute_query_engine(self, state: SalesGraphState) -> dict[str, Any]:
        tool = self._find_selected_tool(state, "query_sales_projects")
        if tool is None:
            return await self._execute_direct_tool(state)

        with trace_step(
            name="sales-execute-query",
            input_data={"tool": "query_sales_projects"},
            metadata={
                "component": "sales-query-engine",
                "thread_id": state.thread_id,
                "tool_name": "query_sales_projects",
                "selection_reason": state.decision.reason if state.decision else None,
                "applied_filters": state.query_spec.get("filter_keys", []),
                "keyword": (state.query_spec.get("arguments") or {}).get("keyword"),
            },
            tags=["sales", "query-engine"],
        ) as trace:
            result = self._coerce_tool_response(
                await tool.ainvoke(state.query_spec.get("arguments") or {})
            )
            trace.update(
                output={
                    "payload_type": self._payload_type(result),
                    "success": self._success_value(result),
                }
            )
            return result

    async def execute_summary_engine(self, state: SalesGraphState) -> dict[str, Any]:
        tool = self._find_selected_tool(state, "get_sales_summary")
        if tool is None:
            return await self._execute_direct_tool(state)

        with trace_step(
            name="sales-execute-summary",
            input_data={"tool": "get_sales_summary"},
            metadata={
                "component": "sales-summary-engine",
                "thread_id": state.thread_id,
                "tool_name": "get_sales_summary",
                "selection_reason": state.decision.reason if state.decision else None,
                "applied_filters": state.query_spec.get("filter_keys", []),
            },
            tags=["sales", "summary-engine"],
        ) as trace:
            result = self._coerce_tool_response(
                await tool.ainvoke(state.query_spec.get("arguments") or {})
            )
            trace.update(
                output={
                    "payload_type": self._payload_type(result),
                    "success": self._success_value(result),
                }
            )
            return result

    async def execute_group_engine(self, state: SalesGraphState) -> dict[str, Any]:
        tool = self._find_selected_tool(state, "get_sales_group_summary")
        if tool is None:
            return await self._execute_direct_tool(state)

        with trace_step(
            name="sales-execute-group-summary",
            input_data={"tool": "get_sales_group_summary"},
            metadata={
                "component": "sales-group-engine",
                "thread_id": state.thread_id,
                "tool_name": "get_sales_group_summary",
                "selection_reason": state.decision.reason if state.decision else None,
                "group_by": (state.query_spec.get("arguments") or {}).get("group_by"),
                "group_date_field": (state.query_spec.get("arguments") or {}).get("group_date_field"),
            },
            tags=["sales", "group-engine"],
        ) as trace:
            result = self._coerce_tool_response(
                await tool.ainvoke(state.query_spec.get("arguments") or {})
            )
            trace.update(
                output={
                    "payload_type": self._payload_type(result),
                    "success": self._success_value(result),
                }
            )
            return result

    async def aggregate_result(self, state: SalesGraphState) -> SalesGraphState:
        aggregated = state.raw_result
        payload = aggregated.get("payload") if isinstance(aggregated, dict) else None
        data = payload.get("data") if isinstance(payload, dict) else {}
        output_count = None
        if isinstance(data, dict):
            output_count = (
                data.get("count")
                or data.get("total_projects")
                or data.get("project_count")
                or len(data.get("groups", []) or [])
            )
        with trace_step(
            name="sales-aggregate-result",
            metadata={
                "component": "sales-aggregate",
                "thread_id": state.thread_id,
                "aggregation_type": state.query_spec.get("response_mode"),
                "output_count": output_count,
            },
            tags=["sales", "aggregate"],
        ):
            state.aggregated_result = aggregated
        return state

    async def build_response_message(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        response_message = self._response_message_for(state)
        with trace_step(
            name="sales-build-response-message",
            metadata={
                "component": "sales-response-builder",
                "thread_id": state.thread_id,
                "payload_type": self._payload_type(state.aggregated_result),
                "response_mode": decision.response_mode.value if decision and decision.response_mode else None,
                "highlight_fields": sorted(
                    set(state.query_spec.get("filter_keys", []))
                    | set(state.query_spec.get("group_keys", []))
                ),
            },
            tags=["sales", "response-builder"],
        ) as trace:
            trace.update(output={"response_message": response_message})
            state.response_message = response_message
        return state

    async def finalize_response(self, state: SalesGraphState) -> dict[str, Any]:
        final = self._inject_response_message(
            state.aggregated_result or self._fallback_text_response(),
            state.response_message,
        )
        final = self._add_response_lead(final, state.decision)
        payload = final.get("payload") if isinstance(final, dict) else None
        with trace_step(
            name="sales-finalize-response",
            metadata={
                "component": "sales-graph-finalize",
                "thread_id": state.thread_id,
                "payload_type": payload.get("type") if isinstance(payload, dict) else None,
                "has_message": bool(payload.get("message")) if isinstance(payload, dict) else False,
                "has_error": bool(final.get("error")) if isinstance(final, dict) else False,
            },
            tags=["sales", "graph"],
        ):
            state.final_response = final
            if final.get("success") and isinstance(state.query_spec, dict):
                self.last_query_context = {
                    "tool_name": state.query_spec.get("tool_name"),
                    "intent": state.query_spec.get("intent"),
                    "response_mode": state.query_spec.get("response_mode"),
                    "arguments": dict(state.query_spec.get("arguments") or {}),
                }
        return final

    @staticmethod
    def _execution_mode_for(
        decision: SalesExecutionPlan | None,
        selected_tools: list[object],
    ) -> str:
        if decision is None or decision.status != SalesPlanStatus.READY:
            return "react_agent_fallback"
        if len(selected_tools) != 1:
            return "react_agent_fallback"
        if decision.tool_name == SalesToolName.PROJECT_LOOKUP:
            return "direct_project_lookup"
        if decision.tool_name == SalesToolName.QUERY:
            return "direct_query_engine"
        if decision.tool_name == SalesToolName.SUMMARY:
            return "direct_summary_engine"
        if decision.tool_name == SalesToolName.GROUP_SUMMARY:
            return "direct_group_engine"
        if decision.tool_name != SalesToolName.AUTO:
            return "direct_tool"
        return "react_agent_fallback"

    @staticmethod
    def _lookup_field_label(field: str) -> str:
        labels = {
            "project_id": "사업 ID",
            "project_name": "사업명",
            "customer_name": "고객사",
            "owner_name": "담당자",
            "department": "부서",
            "project_type": "사업 유형",
            "sales_stage": "사업 단계",
            "priority": "우선순위",
            "memo": "비고",
            "bid_due_date": "입찰 마감일",
            "proposal_due_date": "제안서 제출일",
            "contract_due_date": "계약 예정일",
            "contract_date": "계약일",
            "start_due_date": "착수 예정일",
            "project_end_date": "프로젝트 종료일",
            "business_amount": "사업금액",
            "payment_terms": "지급 조건",
            "advance_rate": "선금 비율",
            "interim_rate": "중도금 비율",
            "balance_rate": "잔금 비율",
            "advance_due_date": "선금 예정일",
            "advance_collected_date": "선금 수금일",
            "interim_due_date": "중도금 예정일",
            "interim_collected_date": "중도금 수금일",
            "balance_due_date": "잔금 예정일",
            "balance_collected_date": "잔금 수금일",
            "advance_amount": "선금액",
            "interim_amount": "중도금액",
            "balance_amount": "잔금액",
            "contract_status": "계약 상태",
            "collection_status": "수금 상태",
            "inspection_status": "검수 상태",
            "tax_invoice_date": "세금계산서 발행일",
        }
        return labels.get(field, field)

    @staticmethod
    def _normalize_query_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
        allowed_keys = {
            "keyword",
            "sales_stage",
            "contract_status",
            "collection_status",
            "inspection_status",
            "owner_name",
            "department",
            "priority",
            "installment_type",
            "uncollected_only",
            "date_field",
            "date_from",
            "date_to",
            "period",
            "within_days",
            "business_amount_min",
            "business_amount_max",
            "top",
            "group_by",
            "group_date_field",
        }
        legacy_date_map = {
            "bid_due": "bid_due_date",
            "proposal_due": "proposal_due_date",
            "contract_due": "contract_due_date",
            "project_end": "project_end_date",
            "advance_due": "advance_due_date",
            "interim_due": "interim_due_date",
            "balance_due": "balance_due_date",
        }

        normalized = dict(arguments)

        date_field_aliases = {
            "bid_deadline": "bid_due_date",
            "bid_due": "bid_due_date",
            "proposal_deadline": "proposal_due_date",
            "proposal_due": "proposal_due_date",
            "contract_deadline": "contract_due_date",
            "contract_due": "contract_due_date",
            "project_end": "project_end_date",
            "advance_due": "advance_due_date",
            "interim_due": "interim_due_date",
            "balance_due": "balance_due_date",
        }
        if normalized.get("date_field"):
            raw_date_field = str(normalized["date_field"]).strip()
            normalized["date_field"] = date_field_aliases.get(
                raw_date_field,
                raw_date_field,
            )

        if "deadline_type" in normalized and "date_field" not in normalized:
            deadline_map = {
                "bid": "bid_due_date",
                "proposal": "proposal_due_date",
                "contract": "contract_due_date",
                "project_end": "project_end_date",
            }
            mapped = deadline_map.get(str(normalized.get("deadline_type")).strip())
            if mapped:
                normalized["date_field"] = mapped

        for legacy_prefix, date_field in legacy_date_map.items():
            if normalized.get(f"{legacy_prefix}_from") or normalized.get(f"{legacy_prefix}_to") or normalized.get(f"{legacy_prefix}_period") or normalized.get(f"{legacy_prefix}_within_days") is not None:
                normalized["date_field"] = normalized.get("date_field") or date_field
                if normalized.get(f"{legacy_prefix}_from"):
                    normalized["date_from"] = normalized.get(f"{legacy_prefix}_from")
                if normalized.get(f"{legacy_prefix}_to"):
                    normalized["date_to"] = normalized.get(f"{legacy_prefix}_to")
                if normalized.get(f"{legacy_prefix}_period"):
                    normalized["period"] = normalized.get(f"{legacy_prefix}_period")
                if normalized.get(f"{legacy_prefix}_within_days") is not None:
                    normalized["within_days"] = normalized.get(f"{legacy_prefix}_within_days")

        return {
            key: value
            for key, value in normalized.items()
            if key in allowed_keys and value not in (None, "", [])
        }

    @staticmethod
    def _normalize_group_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
        allowed_keys = {
            "sales_stage",
            "contract_status",
            "collection_status",
            "inspection_status",
            "owner_name",
            "department",
            "priority",
            "date_field",
            "date_from",
            "date_to",
            "period",
            "within_days",
            "business_amount_min",
            "business_amount_max",
            "group_by",
            "group_date_field",
        }
        normalized = dict(arguments)
        if normalized.get("group_by") is not None:
            normalized["group_by"] = str(normalized["group_by"]).strip()
        if normalized.get("group_date_field") is not None:
            normalized["group_date_field"] = str(normalized["group_date_field"]).strip()
        if normalized.get("group_by") == "date" and not normalized.get("group_date_field"):
            normalized["group_date_field"] = normalized.get("date_field")
        return {
            key: value
            for key, value in normalized.items()
            if key in allowed_keys and value not in (None, "", [])
        }

    def _find_selected_tool(self, state: SalesGraphState, tool_name: str) -> object | None:
        return next(
            (tool for tool in state.selected_tools if getattr(tool, "name", None) == tool_name),
            None,
        )

    async def _execute_direct_tool(self, state: SalesGraphState) -> dict[str, Any]:
        tool = state.selected_tools[0]
        with trace_step(
            name="sales-execute-tool",
            input_data={"tool": getattr(tool, "name", None)},
            metadata={
                "component": "sales-agent-direct-tool",
                "thread_id": state.thread_id,
                "tool_name": getattr(tool, "name", None),
                "reason": state.decision.reason if state.decision else None,
            },
            tags=["sales", "tool-execution"],
        ) as trace:
            structured = self._coerce_tool_response(
                await tool.ainvoke((state.decision.arguments or {}) if state.decision else {})
            )
            trace.update(
                output={
                    "payload_type": self._payload_type(structured),
                    "success": self._success_value(structured),
                }
            )
            return structured

    async def _execute_react_agent(self, state: SalesGraphState) -> dict[str, Any]:
        agent = create_react_agent(
            model=self.llm,
            tools=state.selected_tools,
            checkpointer=self.checkpointer,
            prompt=self.prompt,
        )
        config = get_langchain_config(
            tags=[f"{self.domain_name}-agent"],
            metadata={
                "component": f"{self.domain_name}-agent",
                "thread_id": state.thread_id,
            },
        )
        config["configurable"] = {"thread_id": state.thread_id}
        with trace_step(
            name="sales-react-agent",
            input_data={"message": state.user_message},
            metadata={
                "component": "sales-react-agent",
                "thread_id": state.thread_id,
                "tool_names": [getattr(tool, "name", None) for tool in state.selected_tools],
            },
            tags=["sales", "react-agent"],
        ) as trace:
            result = await agent.ainvoke(
                {"messages": [("user", state.user_message)]},
                config=config,
            )
            structured = self._extract_structured_payload(result["messages"])
            if structured:
                trace.update(
                    output={
                        "payload_type": self._payload_type(structured),
                        "success": self._success_value(structured),
                    }
                )
                return structured

            last_message = result["messages"][-1]
            fallback = {
                "success": True,
                "payload": {
                    "type": "text",
                    "title": None,
                    "message": last_message.content or "처리되었습니다.",
                    "data": {},
                },
                "error": None,
            }
            trace.update(output={"payload_type": "text", "success": True})
            return fallback

    @staticmethod
    def _clarification_response(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> dict[str, Any]:
        return {
            "success": True,
            "payload": {
                "type": "clarification_required",
                "title": "추가 정보가 필요합니다",
                "message": decision.clarification_question,
                "data": {
                    "pending_clarification": {
                        "original_message": user_message,
                        "target_tool": decision.tool_name.value,
                        "base_arguments": decision.arguments,
                        "question": decision.clarification_question,
                        "options": [
                            option.model_dump()
                            for option in decision.clarification_options
                        ],
                        "allow_free_text": decision.allow_free_text,
                    },
                    "missing_information": decision.missing_information,
                    "confidence": decision.confidence,
                },
            },
            "error": None,
        }

    @staticmethod
    def _select_tools(
        tools: list[object],
        decision: SalesExecutionPlan | None,
    ) -> list[object]:
        if decision is None or decision.tool_name == SalesToolName.AUTO:
            return tools
        selected = [
            tool
            for tool in tools
            if getattr(tool, "name", None) == decision.tool_name.value
        ]
        return selected or tools

    @staticmethod
    def _extract_structured_payload(messages: list[Any]) -> dict[str, Any] | None:
        for message in reversed(messages):
            if not isinstance(message, ToolMessage) or not message.content:
                continue
            try:
                payload = json.loads(message.content)
            except Exception:
                continue
            if isinstance(payload, dict) and "payload" in payload:
                return payload
        return None

    @staticmethod
    def _inject_response_message(
        structured: dict[str, Any],
        response_message: str | None,
    ) -> dict[str, Any]:
        if not response_message:
            return structured
        payload = structured.get("payload")
        if not isinstance(payload, dict):
            return structured
        existing = str(payload.get("message") or "").strip()
        payload["message"] = (
            f"{response_message}\n\n{existing}" if existing else response_message
        )
        return structured

    @staticmethod
    def _add_response_lead(
        structured: dict[str, Any],
        decision: SalesExecutionPlan | None,
    ) -> dict[str, Any]:
        payload = structured.get("payload")
        if not isinstance(payload, dict) or payload.get("type") == "clarification_required":
            return structured
        if payload.get("message"):
            return structured
        lead = decision.response_lead if decision is not None else None
        if not lead:
            title = payload.get("title") or "요청하신 영업 정보"
            lead = f"{title} 결과는 다음과 같습니다."
        payload["message"] = str(lead).strip()
        return structured

    def _response_message_for(self, state: SalesGraphState) -> str | None:
        decision = state.decision
        if decision is None:
            return None

        payload_type = self._payload_type(state.aggregated_result)
        arguments = state.query_spec.get("arguments") or {}
        keyword = arguments.get("keyword")
        filter_keys = state.query_spec.get("filter_keys") or []

        if decision.response_mode == SalesResponseMode.DETAIL:
            return "요청하신 사업의 상세 내용을 정리했습니다."

        if decision.response_mode == SalesResponseMode.RECOMMENDATION:
            return "현재 영업 데이터 기준으로 확인이 필요한 추천 항목을 정리했습니다."

        if decision.response_mode == SalesResponseMode.GROUP_SUMMARY:
            group_by = (state.group_spec or {}).get("group_by") or arguments.get("group_by")
            group_date_field = (state.group_spec or {}).get("group_date_field") or arguments.get("group_date_field")
            if group_by == "date" and group_date_field:
                return f"{group_date_field} 기준으로 묶은 영업 현황을 정리했습니다."
            if group_by == "department":
                return "부서별로 묶은 영업 현황을 정리했습니다."
            if group_by == "owner_name":
                return "담당자별로 묶은 영업 현황을 정리했습니다."
            return "조건별로 묶은 영업 현황을 정리했습니다."

        if decision.response_mode == SalesResponseMode.SUMMARY:
            if filter_keys:
                return "선택하신 조건을 기준으로 영업 현황을 요약했습니다."
            return "전체 영업 현황을 기준으로 요약했습니다."

        if payload_type == "sales_project_list":
            if keyword and filter_keys:
                return "검색어와 선택한 조건을 함께 반영한 사업 목록입니다."
            if keyword:
                return "검색어와 일치하는 사업 목록입니다."
            if filter_keys:
                return "선택하신 조건에 맞는 사업 목록입니다."
            return "요청하신 사업 목록입니다."

        return None

    @staticmethod
    def _coerce_tool_response(raw: Any) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
        raise TypeError(f"Unexpected tool response: {type(raw).__name__}")

    @staticmethod
    def _payload_type(structured: dict[str, Any] | None) -> str | None:
        if not isinstance(structured, dict):
            return None
        payload = structured.get("payload")
        if not isinstance(payload, dict):
            return None
        return payload.get("type")

    @staticmethod
    def _success_value(structured: dict[str, Any] | None) -> bool | None:
        if not isinstance(structured, dict):
            return None
        return structured.get("success")

    @staticmethod
    def _fallback_text_response() -> dict[str, Any]:
        return {
            "success": True,
            "payload": {
                "type": "text",
                "title": None,
                "message": "처리되었습니다.",
                "data": {},
            },
            "error": None,
        }
