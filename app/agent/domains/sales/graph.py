import json
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import create_react_agent

from app.agent.domains.sales.execution_validator import SalesExecutionValidator
from app.agent.domains.sales.semantic_intent_planner import SalesSemanticIntentPlanner
from app.agent.domains.sales.sales_slot_extractor import SalesSlotExtractor
from app.agent.domains.sales.clarification_builder import SalesClarificationBuilder
from app.agent.domains.sales.clarification_option_providers import (
    build_option_candidates,
)
from app.agent.domains.sales.requirement_context import build_requirement_context
from app.agent.domains.sales.required_slot_engine import SalesRequiredSlotEngine
from app.agent.domains.sales.project_reference_interpreter import (
    SalesProjectReferenceInterpreter,
)
from app.agent.domains.sales.slot_definitions import SLOT_DEFINITIONS
from app.agent.domains.sales.temporal_interpreter import SalesTemporalInterpreter
from app.agent.domains.sales.temporal_resolver import SalesTemporalResolver
from app.agent.domains.sales.slot_aliases import (
    DATE_FIELD_BASIS_VALUES,
    REQUESTED_FIELD_VALUES,
    normalize_requested_field,
    normalize_requested_fields,
)
from app.agent.contracts import ClarificationOption
from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)

from app.agent.domains.sales.tool_router import SalesToolRouter
from app.observability.langfuse_tracing import get_langchain_config, trace_step


NO_PREVIOUS_SCOPE_MERGE_TOOLS = {
    "get_sales_summary",
}

@dataclass
class SalesGraphState:
    user_message: str
    thread_id: str
    planning_context: dict[str, Any]
    tools: list[object]
    semantic_frame: dict[str, Any] = field(default_factory=dict)
    intent_frame: dict[str, Any] = field(default_factory=dict)
    slot_frame: dict[str, Any] = field(default_factory=dict)
    project_reference_frame: dict[str, Any] = field(default_factory=dict)
    temporal_frame: dict[str, Any] = field(default_factory=dict)
    decision: SalesExecutionPlan | None = None
    selected_tools: list[object] = field(default_factory=list)
    execution_mode: str | None = None
    temporal_scope: dict[str, Any] = field(default_factory=dict)
    query_spec: dict[str, Any] = field(default_factory=dict)
    lookup_spec: dict[str, Any] = field(default_factory=dict)
    group_spec: dict[str, Any] = field(default_factory=dict)
    raw_result: dict[str, Any] | None = None
    aggregated_result: dict[str, Any] | None = None
    response_message: str | None = None
    final_response: dict[str, Any] | None = None


@dataclass
class SalesGraphInput:
    user_message: str
    thread_id: str
    planning_context: dict[str, Any]
    tools: list[object]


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
        self.intent_planner = SalesSemanticIntentPlanner(llm)
        self.slot_extractor = SalesSlotExtractor(llm)
        self.project_reference_interpreter = SalesProjectReferenceInterpreter(llm)
        self.temporal_resolver = SalesTemporalResolver()
        self.temporal_interpreter = SalesTemporalInterpreter(
            llm,
            resolver=self.temporal_resolver,
        )
        self.clarification_builder = SalesClarificationBuilder(llm)
        self.execution_validator = SalesExecutionValidator()
        self.required_slot_engine = SalesRequiredSlotEngine()
        self.graph = self._build_graph()

    async def run(
        self,
        *,
        user_message: str,
        thread_id: str,
        planning_context: dict[str, Any],
        tools: list[object],
    ) -> dict[str, Any]:
        result = await self.graph.ainvoke(
            SalesGraphInput(
                user_message=user_message,
                thread_id=thread_id,
                planning_context=planning_context,
                tools=tools,
            )
        )
        if isinstance(result, SalesGraphState):
            return result.final_response or self._fallback_text_response()
        if isinstance(result, dict):
            return result.get("final_response") or self._fallback_text_response()
        return self._fallback_text_response()

    def _build_graph(self):
        builder = StateGraph(SalesGraphState, input_schema=SalesGraphInput)
        builder.add_node("ingest_context", self.ingest_context)
        builder.add_node("understand_question", self.understand_question)
        builder.add_node("extract_sales_slots", self.extract_sales_slots)
        builder.add_node("detect_project_reference", self.detect_project_reference)
        builder.add_node("interpret_temporal_scope", self.interpret_temporal_scope)
        builder.add_node("build_clarification_if_needed", self.build_clarification_if_needed)
        builder.add_node("map_semantic_intent", self.map_semantic_intent)
        builder.add_node("resolve_project_reference", self.resolve_project_reference)
        builder.add_node("validate_project_reference", self.validate_project_reference)
        builder.add_node("validate_execution_plan", self.validate_execution_plan)
        builder.add_node("plan_sales_query", self.plan_sales_query)
        builder.add_node("apply_required_slot_policy", self.apply_required_slot_policy)
        builder.add_node("merge_previous_scope", self.merge_previous_scope)
        builder.add_node("clarification_response", self.build_clarification_response)
        builder.add_node("unsupported_response", self.build_unsupported_response)
        builder.add_node("select_execution_target", self.select_execution_target)
        builder.add_node("build_project_lookup_spec", self.build_project_lookup_spec)
        builder.add_node("build_query_spec", self.build_query_spec)
        builder.add_node("execute_project_lookup_node", self.execute_project_lookup_node)
        builder.add_node("execute_query_engine_node", self.execute_query_engine_node)
        builder.add_node("execute_summary_engine_node", self.execute_summary_engine_node)
        builder.add_node("execute_group_engine_node", self.execute_group_engine_node)
        builder.add_node("execute_direct_tool_node", self.execute_direct_tool_node)
        builder.add_node("execute_react_fallback_node", self.execute_react_fallback_node)
        builder.add_node("resolve_project_lookup_result", self.resolve_project_lookup_result)
        builder.add_node("aggregate_result", self.aggregate_result)
        builder.add_node("build_response_message", self.build_response_message)
        builder.add_node("finalize_state_response", self.finalize_state_response)

        builder.add_edge(START, "ingest_context")
        builder.add_edge("ingest_context", "understand_question")
        builder.add_edge("understand_question", "extract_sales_slots")
        builder.add_edge("extract_sales_slots", "detect_project_reference")
        builder.add_edge("detect_project_reference", "interpret_temporal_scope")
        builder.add_edge("interpret_temporal_scope", "build_clarification_if_needed")
        builder.add_edge("build_clarification_if_needed", "map_semantic_intent")
        builder.add_edge("map_semantic_intent", "resolve_project_reference")
        builder.add_edge("resolve_project_reference", "validate_project_reference")
        builder.add_edge("validate_project_reference", "validate_execution_plan")
        builder.add_edge("validate_execution_plan", "plan_sales_query")
        builder.add_edge("plan_sales_query", "apply_required_slot_policy")
        builder.add_edge("apply_required_slot_policy", "merge_previous_scope")
        builder.add_conditional_edges(
            "merge_previous_scope",
            self._route_plan_result,
            {
                "clarification": "clarification_response",
                "unsupported": "unsupported_response",
                "continue": "select_execution_target",
            },
        )

        builder.add_edge("clarification_response", END)
        builder.add_edge("unsupported_response", END)
        builder.add_edge("select_execution_target", "build_project_lookup_spec")
        builder.add_edge("build_project_lookup_spec", "build_query_spec")
        builder.add_conditional_edges(
            "build_query_spec",
            self._route_execution_mode,
            {
                "direct_project_lookup": "execute_project_lookup_node",
                "direct_query_engine": "execute_query_engine_node",
                "direct_summary_engine": "execute_summary_engine_node",
                "direct_group_engine": "execute_group_engine_node",
                "direct_tool": "execute_direct_tool_node",
                "react_agent_fallback": "execute_react_fallback_node",
            },
        )
        builder.add_edge("execute_project_lookup_node", "resolve_project_lookup_result")
        builder.add_edge("resolve_project_lookup_result", "aggregate_result")
        builder.add_edge("execute_query_engine_node", "aggregate_result")
        builder.add_edge("execute_summary_engine_node", "aggregate_result")
        builder.add_edge("execute_group_engine_node", "aggregate_result")
        builder.add_edge("execute_direct_tool_node", "aggregate_result")
        builder.add_edge("execute_react_fallback_node", "aggregate_result")
        builder.add_edge("aggregate_result", "build_response_message")
        builder.add_edge("build_response_message", "finalize_state_response")
        builder.add_edge("finalize_state_response", END)
        return builder.compile()

    def _route_plan_result(self, state: SalesGraphState) -> str:
        decision = state.decision
        if decision is not None and decision.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            return "clarification"
        if decision is not None and decision.status == SalesPlanStatus.UNSUPPORTED:
            return "unsupported"
        return "continue"

    def _route_execution_mode(self, state: SalesGraphState) -> str:
        return state.execution_mode or "react_agent_fallback"

    async def build_clarification_response(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-check-plan",
            metadata={
                "component": "sales-graph-branch",
                "thread_id": state.thread_id,
                "status": state.decision.status.value if state.decision else None,
                "reason": state.decision.reason if state.decision else None,
            },
            tags=["sales", "graph"],
        ) as trace:
            if state.decision is None:
                state.final_response = self._fallback_text_response()
            else:
                state.final_response = self._clarification_response(
                    state.user_message,
                    state.decision,
                    expected_slot=(state.semantic_frame or {}).get("required_slot"),
                    slot_metadata=(state.semantic_frame or {}).get("required_slot_metadata"),
                    confidence_meta=(state.semantic_frame or {}).get("confidence_meta"),
                )
            trace.update(output=state.final_response)
        return state

    async def build_unsupported_response(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-check-plan",
            metadata={
                "component": "sales-graph-branch",
                "thread_id": state.thread_id,
                "status": state.decision.status.value if state.decision else None,
                "reason": state.decision.reason if state.decision else None,
            },
            tags=["sales", "graph"],
        ) as trace:
            state.final_response = {
                "success": False,
                "payload": {
                    "type": "text",
                    "title": "?꾩옱 泥섎━?섍린 ?대젮???붿껌",
                    "message": state.decision.reason if state.decision else None,
                    "data": {},
                },
                "error": "unsupported_sales_request",
            }
            trace.update(output=state.final_response)
        return state

    async def execute_project_lookup_node(self, state: SalesGraphState) -> SalesGraphState:
        state.raw_result = await self.execute_project_lookup(state)
        return state

    async def execute_query_engine_node(self, state: SalesGraphState) -> SalesGraphState:
        state.raw_result = await self.execute_query_engine(state)
        return state

    async def execute_summary_engine_node(self, state: SalesGraphState) -> SalesGraphState:
        state.raw_result = await self.execute_summary_engine(state)
        return state

    async def execute_group_engine_node(self, state: SalesGraphState) -> SalesGraphState:
        state.raw_result = await self.execute_group_engine(state)
        return state

    async def execute_direct_tool_node(self, state: SalesGraphState) -> SalesGraphState:
        state.raw_result = await self._execute_direct_tool(state)
        return state

    async def execute_react_fallback_node(self, state: SalesGraphState) -> SalesGraphState:
        state.raw_result = await self._execute_react_agent(state)
        return state

    async def finalize_state_response(self, state: SalesGraphState) -> SalesGraphState:
        state.final_response = await self.finalize_response(state)
        return state

    async def resolve_project_reference(self, state: SalesGraphState) -> SalesGraphState:
        frame = dict(state.project_reference_frame or {})
        decision = state.decision
        raw_phrase = str(
            frame.get("raw_project_phrase")
            or (state.slot_frame or {}).get("project_name_candidate")
            or ""
        ).strip()
        reference_mode = frame.get("reference_mode")
        should_resolve = bool(
            decision
            and decision.intent == SalesExecutionIntent.PROJECT_LOOKUP
            and raw_phrase
            and reference_mode in {"exact_project", "candidate_project"}
        )
        with trace_step(
            name="sales-resolve-project-reference",
            input_data={
                "raw_project_phrase": raw_phrase,
                "reference_mode": reference_mode,
            },
            metadata={
                "component": "sales-project-reference-resolver",
                "thread_id": state.thread_id,
                "should_resolve": should_resolve,
                "reference_confidence": frame.get("confidence"),
            },
            tags=["sales", "project-reference", "entity-resolution"],
        ) as trace:
            if not should_resolve:
                trace.update(output={"resolved": False})
                return state

            tool = self._find_selected_tool(state, "resolve_sales_project") or next(
                (tool for tool in state.tools if getattr(tool, "name", None) == "resolve_sales_project"),
                None,
            )
            if tool is None:
                trace.update(output={"resolved": False, "reason": "resolver_tool_missing"})
                return state

            lookup_arguments = {
                "project_name": raw_phrase,
                "requested_fields": list((decision.arguments or {}).get("requested_fields") or []),
                "project_id": (decision.arguments or {}).get("project_id"),
                "candidate_limit": 5,
            }
            resolved = self._coerce_tool_response(await tool.ainvoke(lookup_arguments))
            frame["resolver_result"] = resolved
            state.project_reference_frame = frame
            trace.update(
                output={
                    "resolved": True,
                    "status": resolved.get("status"),
                    "match_type": resolved.get("match_type"),
                    "candidate_count": len(resolved.get("candidates") or []),
                    "candidates": resolved.get("candidates") or [],
                }
            )
            return state

    async def validate_project_reference(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        frame = dict(state.project_reference_frame or {})
        if decision is None:
            return state

        reference_mode = frame.get("reference_mode")
        raw_phrase = str(
            frame.get("raw_project_phrase")
            or (state.slot_frame or {}).get("project_name_candidate")
            or ""
        ).strip()
        resolver_result = dict(frame.get("resolver_result") or {})
        with trace_step(
            name="sales-validate-project-reference",
            input_data={
                "reference_mode": reference_mode,
                "raw_project_phrase": raw_phrase,
                "resolver_result": resolver_result,
            },
            metadata={
                "component": "sales-project-reference-validator",
                "thread_id": state.thread_id,
                "intent": decision.intent.value if decision.intent else None,
                "response_mode": decision.response_mode.value if decision.response_mode else None,
                "reference_confidence": frame.get("confidence"),
            },
            tags=["sales", "project-reference", "validation"],
        ) as trace:
            if decision.intent == SalesExecutionIntent.PROJECT_LOOKUP and not raw_phrase:
                trace.update(output={"validated": False, "reason": "missing_phrase"})
                return state

            if decision.intent == SalesExecutionIntent.PROJECT_LIST and reference_mode == "related_projects" and raw_phrase:
                arguments = dict(decision.arguments or {})
                if not arguments.get("keyword"):
                    arguments["keyword"] = raw_phrase
                    decision.arguments = arguments
                    state.decision = decision
                trace.update(
                    output={
                        "validated": True,
                        "applied_keyword": arguments.get("keyword"),
                        "reference_reason": frame.get("reason"),
                    }
                )
                return state

            if decision.intent != SalesExecutionIntent.PROJECT_LOOKUP:
                trace.update(output={"validated": True, "skipped": True})
                return state

            if reference_mode == "related_projects":
                await self._set_project_reference_clarification(
                    state,
                    missing_information=["project_reference_mode"],
                    reason="특정 사업 1건인지 관련 사업 목록인지 확인이 필요합니다.",
                    option_candidates=[
                        ClarificationOption(
                            id="single_project",
                            label="특정 사업 하나",
                            description="정확히 하나의 사업 상세를 보고 싶습니다.",
                            arguments_patch={},
                        ),
                        ClarificationOption(
                            id="related_projects",
                            label="관련 사업 목록",
                            description="관련된 사업들을 목록으로 보고 싶습니다.",
                            arguments_patch={"keyword": raw_phrase},
                        ),
                    ],
                    expected_slot="project_reference_mode",
                    slot_metadata={
                        "name": "project_reference_mode",
                        "description": "특정 사업 하나인지 관련 사업 목록인지",
                        "examples": ["특정 사업 하나", "관련 사업 목록"],
                    },
                )
                trace.update(output={"validated": False, "reason": "related_projects_requires_confirmation"})
                return state

            status = resolver_result.get("status")
            match_type = resolver_result.get("match_type")
            if status == "matched" and match_type in {"exact", "project_id"} and isinstance(resolver_result.get("project"), dict):
                project = dict(resolver_result["project"])
                arguments = dict(decision.arguments or {})
                arguments["project_id"] = project.get("project_id")
                arguments["project_name"] = project.get("project_name") or raw_phrase
                decision.arguments = arguments
                state.decision = decision
                trace.update(
                    output={
                        "validated": True,
                        "matched_project_id": project.get("project_id"),
                        "match_type": match_type,
                    }
                )
                return state

            candidates = resolver_result.get("candidates") or []
            if status == "ambiguous" and candidates:
                await self._set_project_reference_clarification(
                    state,
                    missing_information=["project_name"],
                    reason="사업명 해석 또는 데이터 매칭 확신도가 낮아 후보 확인이 필요합니다.",
                    option_candidates=self._project_candidate_options(candidates),
                    expected_slot="project_identifier",
                    slot_metadata={
                        "name": "project_identifier",
                        "description": "조회할 사업 식별자",
                        "examples": [str(candidate.get("project_name") or "") for candidate in candidates[:3]],
                    },
                )
                trace.update(
                    output={
                        "validated": False,
                        "reason": "ambiguous_candidate_match",
                        "candidate_scores": candidates,
                    }
                )
                return state

            trace.update(
                output={
                    "validated": status == "matched",
                    "status": status,
                    "match_type": match_type,
                    "candidate_scores": candidates,
                }
            )
            return state

    async def validate_execution_plan(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-validate-execution-plan",
            metadata={
                "component": "sales-execution-validator",
                "thread_id": state.thread_id,
                "has_decision": state.decision is not None,
            },
            tags=["sales", "execution-validator"],
        ) as trace:
            state.decision = self.execution_validator.validate(state.decision)
            trace.update(
                output={
                    "status": state.decision.status.value if state.decision else None,
                    "tool_name": state.decision.tool_name.value if state.decision and state.decision.tool_name else None,
                    "arguments": state.decision.arguments if state.decision else {},
                    "missing_information": state.decision.missing_information if state.decision else [],
                    "reason": state.decision.reason if state.decision else None,
                }
            )
        return state

    async def ingest_context(self, graph_input: SalesGraphInput) -> SalesGraphState:
        user_message = graph_input.user_message
        thread_id = graph_input.thread_id
        planning_context = graph_input.planning_context
        tools = graph_input.tools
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

    async def understand_question(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-understand-question",
            input_data={"message": state.user_message},
            metadata={
                "component": "sales-intent-planner",
                "thread_id": state.thread_id,
            },
            tags=["sales", "intent-planner"],
        ) as trace:
            intent_plan = await self.intent_planner.plan(
                state.user_message,
                state.planning_context,
            )

            state.intent_frame = intent_plan.model_dump()
            trace.update(output=state.intent_frame)

        return state


    async def extract_sales_slots(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-extract-slots",
            input_data={"message": state.user_message},
            metadata={
                "component": "sales-slot-extractor",
                "thread_id": state.thread_id,
            },
            tags=["sales", "slot-extractor"],
        ) as trace:
            slot_plan = await self.slot_extractor.extract(
                state.user_message,
                state.planning_context,
            )

            state.slot_frame = slot_plan.model_dump()
            trace.update(output=state.slot_frame)

        return state

    async def detect_project_reference(self, state: SalesGraphState) -> SalesGraphState:
        slot_frame = dict(state.slot_frame or {})
        with trace_step(
            name="sales-detect-project-reference",
            input_data={
                "message": state.user_message,
                "project_name_candidate": slot_frame.get("project_name_candidate"),
                "requested_fields": slot_frame.get("requested_fields") or [],
            },
            metadata={
                "component": "sales-project-reference-interpreter",
                "thread_id": state.thread_id,
            },
            tags=["sales", "project-reference"],
        ) as trace:
            interpreted = await self.project_reference_interpreter.interpret(
                user_message=state.user_message,
                planning_context=state.planning_context,
                slot_frame=slot_frame,
            )
            state.project_reference_frame = interpreted
            trace.update(output=interpreted)
        return state


    async def interpret_temporal_scope(self, state: SalesGraphState) -> SalesGraphState:
        slot_frame = dict(state.slot_frame or {})
        temporal_scope = dict(slot_frame.get("temporal_scope") or {})
        temporal_hint = slot_frame.get("temporal_hint")
        with trace_step(
            name="sales-interpret-temporal-scope",
            input_data={
                "message": state.user_message,
                "temporal_scope": temporal_scope,
                "temporal_hint": temporal_hint,
            },
            metadata={
                "component": "sales-temporal-interpreter",
                "thread_id": state.thread_id,
            },
            tags=["sales", "temporal-interpreter"],
        ) as trace:
            interpreted = await self.temporal_interpreter.interpret(
                user_message=state.user_message,
                planning_context=state.planning_context,
                temporal_scope=temporal_scope,
                temporal_hint=(
                    str(temporal_hint).strip() if temporal_hint not in (None, "") else None
                ),
            )
            resolved = dict(interpreted.get("temporal_scope") or {})
            state.temporal_frame = interpreted
            slot_frame["temporal_scope"] = resolved
            state.slot_frame = slot_frame
            trace.update(
                output={
                    "needs_clarification": interpreted.get("needs_clarification"),
                    "confidence": interpreted.get("confidence"),
                    "raw_expression": interpreted.get("raw_expression"),
                    "period": resolved.get("period"),
                    "date_from": resolved.get("date_from"),
                    "date_to": resolved.get("date_to"),
                    "period_label": resolved.get("period_label"),
                    "temporal_scope": resolved,
                }
            )
        return state


    async def build_clarification_if_needed(self, state: SalesGraphState) -> SalesGraphState:
        intent_frame = state.intent_frame or {}
        slot_frame = state.slot_frame or {}
        temporal_frame = state.temporal_frame or {}
        temporal_scope = dict(
            temporal_frame.get("temporal_scope")
            or slot_frame.get("temporal_scope")
            or {}
        )

        if temporal_frame.get("needs_clarification"):
            state.semantic_frame = {
                **intent_frame,
                **slot_frame,
                "intent": "clarification",
                "temporal_scope": temporal_scope,
                "clarification_question": temporal_frame.get("clarification_question")
                or "어느 기간을 기준으로 볼까요?",
                "clarification_options": [],
                "ambiguities": ["temporal_scope"],
            }
            return state

        needs_clarification = (
            intent_frame.get("intent") == "clarification"
            or bool(intent_frame.get("ambiguities"))
        )

        if not needs_clarification:
            state.semantic_frame = {
                **intent_frame,
                **slot_frame,
                "project_reference": dict(state.project_reference_frame or {}),
                "temporal_scope": temporal_scope,
                "clarification_question": None,
                "clarification_options": [],
            }
            return state

        current_arguments = {
            **dict(slot_frame.get("filters") or {}),
            **temporal_scope,
        }

        with trace_step(
            name="sales-build-clarification",
            input_data={
                "message": state.user_message,
                "ambiguities": intent_frame.get("ambiguities") or [],
                "current_arguments": current_arguments,
            },
            metadata={
                "component": "sales-clarification-builder",
                "thread_id": state.thread_id,
            },
            tags=["sales", "clarification-builder"],
        ) as trace:
            clarification_plan = await self.clarification_builder.build(
                user_message=state.user_message,
                planning_context=state.planning_context,
                ambiguities=list(intent_frame.get("ambiguities") or []),
                current_arguments=current_arguments,
            )

            state.semantic_frame = {
                **intent_frame,
                **slot_frame,
                "project_reference": dict(state.project_reference_frame or {}),
                "temporal_scope": temporal_scope,
                "clarification_question": clarification_plan.clarification_question,
                "clarification_options": [
                    option.model_dump()
                    for option in clarification_plan.clarification_options
                ],
            }

            trace.update(output=state.semantic_frame)

        return state

    async def map_semantic_intent(self, state: SalesGraphState) -> SalesGraphState:
        frame = state.semantic_frame or {}
        mapped = self._execution_plan_from_semantic_frame(frame)
        with trace_step(
            name="sales-map-semantic-intent",
            metadata={
                "component": "sales-semantic-mapper",
                "thread_id": state.thread_id,
                "response_shape": frame.get("response_shape"),
                "metric": frame.get("metric"),
                "mapped": mapped is not None,
            },
            tags=["sales", "semantic-mapper"],
        ) as trace:
            if mapped is not None:
                state.decision = mapped
            trace.update(
                output={
                    "mapped": mapped is not None,
                    "tool_name": mapped.tool_name.value if mapped and mapped.tool_name else None,
                    "arguments": mapped.arguments if mapped else {},
                    "reason": mapped.reason if mapped else None,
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
            if state.decision is not None:
                trace.update(
                    output={
                        "used_fallback": False,
                        "status": state.decision.status.value,
                        "tool_name": state.decision.tool_name.value
                        if state.decision.tool_name
                        else None,
                        "arguments": state.decision.arguments,
                        "reason": "semantic mapper에서 실행 계획을 확정했습니다.",
                    }
                )
                return state

            state.decision = SalesExecutionPlan(
                status=SalesPlanStatus.NEEDS_CLARIFICATION,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments={},
                confidence=0.0,
                reason="Semantic Planner가 실행 계획을 확정하지 못했습니다.",
                missing_information=["intent"],
                clarification_question="어떤 영업 정보를 조회할까요? 예: 사업 목록, 전체 요약, 담당자별 현황",
            )

            trace.update(
                output={
                    "used_fallback": False,
                    "status": state.decision.status.value,
                    "tool_name": state.decision.tool_name.value,
                    "arguments": state.decision.arguments,
                    "reason": state.decision.reason,
                }
            )

        return state

    async def apply_required_slot_policy(self, state: SalesGraphState) -> SalesGraphState:
        temporal_scope = dict(
            (state.temporal_frame or {}).get("temporal_scope")
            or (state.slot_frame or {}).get("temporal_scope")
            or {}
        )
        requirement_context = build_requirement_context(
            user_message=state.user_message,
            intent_frame=state.intent_frame or {},
            slot_frame=state.slot_frame or {},
            temporal_scope=temporal_scope,
            decision=state.decision,
        )
        policy_result = self.required_slot_engine.evaluate(requirement_context)

        with trace_step(
            name="sales-apply-required-slot-policy",
            input_data={
                "response_shape": requirement_context.response_shape,
                "tool_name": requirement_context.tool_name,
                "arguments": requirement_context.current_arguments,
            },
            metadata={
                "component": "sales-required-slot-policy",
                "thread_id": state.thread_id,
                "decision_status": state.decision.status.value if state.decision else None,
            },
            tags=["sales", "required-slot-policy"],
        ) as trace:
            if policy_result is None or state.decision is None:
                trace.update(output={"applied": False, "missing_information": []})
                return state

            slot_definition = SLOT_DEFINITIONS[policy_result.primary_slot]
            option_candidates = build_option_candidates(
                slot_definition.option_provider_key,
                current_arguments=requirement_context.current_arguments,
            )
            clarification_question = await self.clarification_builder.build_required_slot_question(
                user_message=state.user_message,
                planning_context=state.planning_context,
                expected_slot=policy_result.primary_slot,
                missing_information=policy_result.missing_slots,
                current_arguments=requirement_context.current_arguments,
                slot_definition=slot_definition,
                option_candidates=[
                    option.model_dump()
                    for option in option_candidates
                ],
            )

            state.decision.status = SalesPlanStatus.NEEDS_CLARIFICATION
            state.decision.missing_information = policy_result.missing_slots
            state.decision.clarification_question = clarification_question.clarification_question
            state.decision.clarification_options = [
                option
                if isinstance(option, ClarificationOption)
                else ClarificationOption.model_validate(
                    option.model_dump() if hasattr(option, "model_dump") else option
                )
                for option in option_candidates
            ]
            state.decision.allow_free_text = True
            state.decision.reason = policy_result.reason
            state.semantic_frame = {
                **dict(state.semantic_frame or {}),
                "required_slot": policy_result.primary_slot,
                "required_slot_missing": list(policy_result.missing_slots),
                "required_slot_metadata": {
                    "name": slot_definition.name,
                    "description": slot_definition.description,
                    "examples": list(slot_definition.examples),
                },
            }

            trace.update(
                output={
                    "applied": True,
                    "primary_slot": policy_result.primary_slot,
                    "missing_information": policy_result.missing_slots,
                    "question": clarification_question.clarification_question,
                    "option_count": len(option_candidates),
                }
            )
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
        ) as trace:
            if decision is not None and decision.status == SalesPlanStatus.NEEDS_CLARIFICATION:
                response = self._clarification_response(state.user_message, decision)
                trace.update(output=response)
                return response

            if decision is not None and decision.status == SalesPlanStatus.UNSUPPORTED:
                response = {
                    "success": False,
                    "payload": {
                        "type": "text",
                        "title": "현재 처리하기 어려운 요청",
                        "message": decision.reason,
                        "data": {},
                    },
                    "error": "unsupported_sales_request",
                }
                trace.update(output=response)
                return response

            trace.update(output=None)

        return None


    async def merge_previous_scope(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        previous = state.planning_context.get("previous_query_context") or {}
        previous_arguments = dict(previous.get("arguments") or {})

        if decision and decision.tool_name in NO_PREVIOUS_SCOPE_MERGE_TOOLS:
            with trace_step(
                name="sales-merge-previous-scope",
                metadata={
                    "component": "sales-followup-scope",
                    "thread_id": state.thread_id,
                    "continue_previous_scope": decision.continue_previous_scope,
                    "previous_filter_keys": sorted(previous_arguments.keys()),
                    "new_filter_keys": sorted((decision.arguments or {}).keys()),
                    "merged": False,
                    "skip_reason": "tool_does_not_accept_previous_scope",
                },
                tags=["sales", "graph", "followup-scope"],
            ) as trace:
                trace.update(output={"merged_arguments": decision.arguments or {}})
            return state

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
            else:
                trace.update(output={"merged_arguments": decision.arguments or {} if decision else {}})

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
                if key not in {"keyword", "group_by", "group_date_field"}
                and value not in (None, "", [])
            ),
            "group_keys": sorted(
                key
                for key, value in arguments.items()
                if key in {"group_by", "group_date_field"}
                and value not in (None, "", [])
            ),
        }

        with trace_step(
            name="sales-build-query-spec",
            input_data={
                "decision_arguments": decision.arguments if decision else {},
                "normalized_arguments": arguments,
            },
            metadata={
                "component": "sales-query-spec",
                "thread_id": state.thread_id,
                "query_mode": query_spec["response_mode"],
                "tool_name": query_spec["tool_name"],
                "has_keyword": query_spec["has_keyword"],
                "filter_keys": query_spec["filter_keys"],
                "group_keys": query_spec["group_keys"],
                "date_basis": arguments.get("date_basis"),
                "date_field": arguments.get("date_field"),
                "date_from": arguments.get("date_from"),
                "date_to": arguments.get("date_to"),
                "period": arguments.get("period"),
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
        requested_fields = normalize_requested_fields(
            list(result.get("requested_fields") or [])
        )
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
                answers = [
                    self._project_field_answer(project, field)
                    for field in requested_fields
                ]
                answers = [answer for answer in answers if answer is not None]
                answer = answers[0] if len(answers) == 1 else None
                message = f"{project.get('project_name') or '해당 사업'}의 {field_text}은 다음과 같습니다."
                if answer is not None:
                    message = (
                        f"{project.get('project_name') or '해당 사업'}의 "
                        f"{answer['label']}은 {answer['formatted_value']}입니다."
                    )
                state.raw_result = {
                    "success": True,
                    "payload": {
                        "type": "sales_project_detail",
                        "title": project.get("project_name") or "사업 상세 정보",
                        "message": message,
                        "data": {
                            "found": True,
                            "project": project,
                            "requested_fields": requested_fields,
                            "answer": answer,
                            "answers": answers,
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

        arguments = dict(state.query_spec.get("arguments") or {})

        with trace_step(
            name="sales-execute-query",
            input_data={
                "tool_name": "query_sales_projects",
                "arguments": arguments,
                "query_spec": state.query_spec,
            },
            metadata={
                "component": "sales-query-engine",
                "thread_id": state.thread_id,
                "tool_name": "query_sales_projects",
                "selection_reason": state.decision.reason if state.decision else None,
                "applied_filters": state.query_spec.get("filter_keys", []),
                "keyword": arguments.get("keyword"),
                "date_basis": arguments.get("date_basis"),
                "date_field": arguments.get("date_field"),
                "date_from": arguments.get("date_from"),
                "date_to": arguments.get("date_to"),
                "period": arguments.get("period"),
                "within_days": arguments.get("within_days"),
            },
            tags=["sales", "query-engine"],
        ) as trace:
            result = self._coerce_tool_response(
                await tool.ainvoke(arguments)
            )

            payload = result.get("payload") if isinstance(result, dict) else {}
            data = payload.get("data") if isinstance(payload, dict) else {}

            trace.update(
                output={
                    "payload_type": self._payload_type(result),
                    "success": self._success_value(result),
                    "title": payload.get("title") if isinstance(payload, dict) else None,
                    "message": payload.get("message") if isinstance(payload, dict) else None,
                    "count": data.get("count") if isinstance(data, dict) else None,
                    "returned_count": data.get("returned_count") if isinstance(data, dict) else None,
                    "filters": data.get("filters") if isinstance(data, dict) else None,
                    "projects_preview": (data.get("projects") or [])[:3] if isinstance(data, dict) else [],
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
            payload = result.get("payload") if isinstance(result, dict) else {}
            data = payload.get("data") if isinstance(payload, dict) else {}

            trace.update(
                output={
                    "payload_type": self._payload_type(result),
                    "success": self._success_value(result),

                    "filters": data.get("filters"),
                    "metric_summary": data.get("metric_summary"),

                    "total_projects": data.get("total_projects"),
                    "total_expected_collection_amount": data.get("total_expected_collection_amount"),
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
            input_data={
                "raw_payload_type": self._payload_type(aggregated),
                "query_spec": state.query_spec,
            },
            metadata={
                "component": "sales-aggregate",
                "thread_id": state.thread_id,
                "aggregation_type": state.query_spec.get("response_mode"),
                "output_count": output_count,
            },
            tags=["sales", "aggregate"],
        ) as trace:
            state.aggregated_result = aggregated
            trace.update(
                output={
                    "payload_type": self._payload_type(aggregated),
                    "success": self._success_value(aggregated),
                    "output_count": output_count,
                    "filters": data.get("filters") if isinstance(data, dict) else None,
                }
            )
        return state

    async def build_response_message(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        response_message = self._response_message_for(state)
        temporal_prefix = self._temporal_response_prefix(state)
        if temporal_prefix:
            response_message = self._prepend_temporal_prefix(
                temporal_prefix,
                response_message,
            )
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
    def _execution_plan_from_semantic_frame(
        frame: dict[str, Any],
    ) -> SalesExecutionPlan | None:
        intent = frame.get("intent")
        response_mode = frame.get("response_mode")
        filters = dict(frame.get("filters") or {})
        temporal_scope = dict(frame.get("temporal_scope") or {})

        arguments = {
            **filters,
            **temporal_scope,
        }


        collection_state = frame.get("collection_state")
        date_basis = frame.get("date_basis")
        if date_basis not in (None, "", []):
            arguments["date_basis"] = date_basis

            if date_basis in DATE_FIELD_BASIS_VALUES:
                arguments["date_field"] = date_basis

        for key in ("requested_fields", "aggregation", "metric"):
            value = frame.get(key)
            if value not in (None, "", []):
                arguments[key] = value

        date_basis = frame.get("date_basis")
        if date_basis not in (None, "", []):
            arguments["date_field"] = date_basis
            arguments["date_basis"] = date_basis

        confidence = max(float(frame.get("confidence") or 0.0), 0.8)
        reason = frame.get("reason") or "Semantic planner 결과를 실행 계획으로 매핑했습니다."

        if intent == "clarification" or frame.get("ambiguities"):
            clarification_options = []
            for option in frame.get("clarification_options") or []:
                try:
                    clarification_options.append(ClarificationOption.model_validate(option))
                except Exception:
                    continue

            return SalesExecutionPlan(
                status=SalesPlanStatus.NEEDS_CLARIFICATION,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments=arguments,
                confidence=confidence,
                reason=reason,
                missing_information=list(frame.get("ambiguities") or []),
                clarification_question=(
                    frame.get("clarification_question")
                    or "조회 기준을 조금 더 확인해야 합니다."
                ),
                clarification_options=clarification_options,
                allow_free_text=True,
            )

        if intent == "project_field":
            project_name = str(frame.get("project_name_candidate") or "").strip()
            requested_fields = [
                field
                for field in normalize_requested_fields(list(frame.get("requested_fields") or []))
                if field in REQUESTED_FIELD_VALUES
            ]
            requested_fields_confidence = frame.get("requested_fields_confidence")
            if not project_name or not requested_fields:
                return SalesExecutionPlan(
                    status=SalesPlanStatus.NEEDS_CLARIFICATION,
                    tool_name=SalesToolName.PROJECT_LOOKUP,
                    intent=SalesExecutionIntent.PROJECT_LOOKUP,
                    response_mode=SalesResponseMode.DETAIL,
                    arguments=arguments,
                    confidence=confidence,
                    reason="사업명 또는 조회 필드가 부족합니다.",
                    missing_information=["project_name", "requested_fields"],
                    clarification_question="어떤 사업의 어떤 정보를 조회할까요?",
                )

            if requested_fields_confidence is not None and float(requested_fields_confidence) < 0.75:
                return SalesExecutionPlan(
                    status=SalesPlanStatus.NEEDS_CLARIFICATION,
                    tool_name=SalesToolName.PROJECT_LOOKUP,
                    intent=SalesExecutionIntent.PROJECT_LOOKUP,
                    response_mode=SalesResponseMode.DETAIL,
                    arguments={"project_name": project_name},
                    confidence=max(min(float(requested_fields_confidence), 1.0), 0.0),
                    reason="요청한 상세 항목 해석 확신도가 낮아 추가 확인이 필요합니다.",
                    missing_information=["requested_fields"],
                    clarification_question="어떤 정보를 자세히 보고 싶은지 알려주세요.",
                )

            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.PROJECT_LOOKUP,
                intent=SalesExecutionIntent.PROJECT_LOOKUP,
                response_mode=SalesResponseMode.DETAIL,
                arguments={
                    "project_name": project_name,
                    "requested_fields": requested_fields,
                    "candidate_limit": 5,
                },
                confidence=confidence,
                reason=reason,
            )

        if intent == "project_list":
            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments=arguments,
                confidence=confidence,
                reason=reason,
                continue_previous_scope=bool(frame.get("continue_previous_scope")),
            )

        if intent == "summary":
            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments=arguments,
                confidence=confidence,
                reason=reason,
                continue_previous_scope=bool(frame.get("continue_previous_scope")),
            )

        if intent == "group_summary":
            group_by = frame.get("group_by")
            group_date_field = frame.get("group_date_field")
            if group_by:
                arguments["group_by"] = group_by
            if group_date_field:
                arguments["group_date_field"] = group_date_field

            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.GROUP_SUMMARY,
                intent=SalesExecutionIntent.GROUP_SUMMARY,
                response_mode=SalesResponseMode.GROUP_SUMMARY,
                arguments=arguments,
                confidence=confidence,
                reason=reason,
                continue_previous_scope=bool(frame.get("continue_previous_scope")),
            )

        if intent == "recommendation":
            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.RECOMMENDATIONS,
                intent=SalesExecutionIntent.RECOMMENDATION,
                response_mode=SalesResponseMode.RECOMMENDATION,
                arguments=arguments,
                confidence=confidence,
                reason=reason,
            )

        return None

    @classmethod
    def _project_field_answer(cls, project: dict[str, Any], field: str) -> dict[str, Any] | None:
        # Get value even if key doesn't exist (will be None)
        field_key = normalize_requested_field(field)

        value = project.get(field_key)
        value_type = cls._answer_value_type(field_key)

        return {
            "label": cls._lookup_field_label(field_key),
            "field": field_key,
            "raw_field": field,
            "value": value,
            "value_type": value_type,
            "formatted_value": cls._format_answer_value(value, value_type),
        }
    @staticmethod
    def _answer_value_type(field: str) -> str:
        if field.endswith("_date") or field in {"contract_date", "tax_invoice_date"}:
            return "date"
        if field.endswith("_amount") or field in {"business_amount", "uncollected_amount"}:
            return "money"
        if field.endswith("_rate"):
            return "rate"
        return "text"

    @staticmethod
    def _format_answer_value(value: Any, value_type: str) -> str:
        if value in (None, ""):
            return "미등록"
        if value_type == "money":
            try:
                return f"{float(value):,.0f}원"
            except (TypeError, ValueError):
                return str(value)
        if value_type == "rate":
            try:
                return f"{float(value):,.0f}%"
            except (TypeError, ValueError):
                return str(value)
        if value_type == "date":
            return str(value)[:10]
        return str(value)

    

    async def _set_project_reference_clarification(
        self,
        state: SalesGraphState,
        *,
        missing_information: list[str],
        reason: str,
        option_candidates: list[ClarificationOption],
        expected_slot: str,
        slot_metadata: dict[str, Any],
    ) -> None:
        decision = state.decision
        if decision is None:
            return
        slot_definition = SLOT_DEFINITIONS.get(expected_slot)
        if slot_definition is not None:
            clarification_question = await self.clarification_builder.build_required_slot_question(
                user_message=state.user_message,
                planning_context=state.planning_context,
                expected_slot=expected_slot,
                missing_information=missing_information,
                current_arguments=dict(decision.arguments or {}),
                slot_definition=slot_definition,
                option_candidates=[option.model_dump() for option in option_candidates],
            )
            question = clarification_question.clarification_question
        else:
            clarification_plan = await self.clarification_builder.build(
                user_message=state.user_message,
                planning_context=state.planning_context,
                ambiguities=[],
                current_arguments=dict(decision.arguments or {}),
                missing_information=missing_information,
                slot_metadata=slot_metadata,
                option_candidates=[option.model_dump() for option in option_candidates],
            )
            question = clarification_plan.clarification_question

        decision.status = SalesPlanStatus.NEEDS_CLARIFICATION
        decision.reason = reason
        decision.missing_information = list(missing_information)
        decision.clarification_question = question
        decision.clarification_options = option_candidates
        decision.allow_free_text = True
        state.decision = decision
        state.semantic_frame = {
            **dict(state.semantic_frame or {}),
            "required_slot": expected_slot,
            "required_slot_metadata": slot_metadata,
            "confidence_meta": self._project_reference_confidence_meta(state),
        }

    @staticmethod
    def _project_candidate_options(candidates: list[dict[str, Any]]) -> list[ClarificationOption]:
        return [
            ClarificationOption(
                id=f"project_{index}",
                label=str(candidate.get("project_name") or candidate.get("project_id") or f"후보 {index}"),
                description=" / ".join(
                    str(value)
                    for value in (
                        candidate.get("customer_name"),
                        candidate.get("owner_name"),
                        f"score={candidate.get('score')}",
                    )
                    if value not in (None, "", [])
                ) or None,
                arguments_patch={
                    "project_id": candidate.get("project_id"),
                    "project_name": candidate.get("project_name"),
                },
            )
            for index, candidate in enumerate(candidates[:5], start=1)
        ]

    @staticmethod
    def _project_reference_confidence_meta(state: SalesGraphState) -> dict[str, Any]:
        frame = dict(state.project_reference_frame or {})
        resolver_result = dict(frame.get("resolver_result") or {})
        return {
            "project_reference": {
                "reference_mode": frame.get("reference_mode"),
                "raw_project_phrase": frame.get("raw_project_phrase"),
                "anchor_terms": list(frame.get("anchor_terms") or []),
                "confidence": frame.get("confidence"),
                "reason": frame.get("reason"),
            },
            "resolver": {
                "status": resolver_result.get("status"),
                "match_type": resolver_result.get("match_type"),
                "query": resolver_result.get("query"),
                "candidates": list(resolver_result.get("candidates") or []),
            },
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
        *,
        expected_slot: str | None = None,
        slot_metadata: dict[str, Any] | None = None,
        confidence_meta: dict[str, Any] | None = None,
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
                        "expected_slot": expected_slot,
                        "missing_information": decision.missing_information,
                        "slot_metadata": slot_metadata or {},
                        "confidence_meta": confidence_meta or {},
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
            return None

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
    def _prepend_temporal_prefix(prefix: str | None, message: str | None) -> str | None:
        if not prefix:
            return message
        if not message:
            return prefix
        return f"{prefix} {message}"

    def _temporal_response_prefix(self, state: SalesGraphState) -> str | None:
        temporal_scope = dict(
            (state.temporal_frame or {}).get("temporal_scope")
            or ((state.query_spec or {}).get("arguments") or {})
        )
        date_from = temporal_scope.get("date_from")
        date_to = temporal_scope.get("date_to")
        if not date_from and not date_to:
            return None
        range_text = self._temporal_range_text(date_from, date_to)
        arguments = (state.query_spec or {}).get("arguments") or {}
        date_field = arguments.get("date_field") or arguments.get("date_basis")
        if date_field:
            return f"{self._lookup_field_label(str(date_field))} 기준 {range_text} 기간입니다."
        return f"{range_text} 기간입니다."

    @staticmethod
    def _temporal_range_text(date_from: str | None, date_to: str | None) -> str:
        if date_from and date_to:
            return f"{date_from}부터 {date_to}까지"
        if date_from:
            return f"{date_from}부터"
        return f"{date_to}까지"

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
