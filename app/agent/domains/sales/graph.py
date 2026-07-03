import json
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import create_react_agent

from app.agent.domains.sales.execution_validator import SalesExecutionValidator
from app.agent.domains.sales.capability_registry import SUMMARY_COMPOSABLE_METRICS
from app.agent.domains.sales.capability_review import (
    SalesCapabilityReview,
    SalesCapabilityReviewer,
)
from app.agent.domains.sales.canonical_frame_reducer import (
    build_canonical_sales_frame,
)
from app.agent.domains.sales.execution_plan_builder import (
    build_execution_plan_from_semantic_frame,
    has_executable_amount_summary,
)
from app.agent.domains.sales.schema_linker import SalesSchemaLinker
from app.agent.domains.sales.semantic_intent_planner import (
    canonicalize_sales_intent_plan,
    is_rate_limit_error,
    SalesSemanticIntentPlanner,
    SalesSemanticPlanCritic,
)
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
from app.agent.domains.sales.information_sufficiency import (
    RequirementExtractor,
    ResultDescriptorBuilder,
    SufficiencyEvaluator,
)
from app.agent.domains.sales.intent_correction import force_ranked_row_list_frame
from app.agent.domains.sales.response_builder import SalesResponseMessageBuilder
from app.agent.domains.sales.slot_definitions import SLOT_DEFINITIONS
from app.agent.domains.sales.temporal_interpreter import SalesTemporalInterpreter
from app.agent.domains.sales.temporal_resolver import SalesTemporalResolver
from app.agent.domains.sales.slot_aliases import (
    REQUESTED_FIELD_VALUES,
    classify_date_basis,
    is_executable_date_field,
    is_semantic_only_date_basis,
    normalize_requested_field,
    normalize_requested_fields,
)
from app.agent.domains.sales.sales_semantic_policy import (
    amount_metric_for_installment,
    collection_filters_for_state,
    resolve_date_field_binding,
)
from app.agent.domains.sales.sales_semantics import (
    is_uncollected_state,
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
    SalesToolName.SUMMARY,
}

EXECUTION_DATE_FIELDS = {
    "bid_due_date",
    "proposal_due_date",
    "contract_due_date",
    "contract_date",
    "start_due_date",
    "project_end_date",
    "advance_due_date",
    "interim_due_date",
    "balance_due_date",
    "advance_collected_date",
    "interim_collected_date",
    "balance_collected_date",
    "tax_invoice_date",
}

DATE_RELATED_DISPLAY_FIELDS = [
    "proposal_due_date",
    "contract_due_date",
    "contract_date",
    "start_due_date",
    "project_end_date",
]

AMOUNT_RELATED_DISPLAY_FIELDS = [
    "business_amount",
    "advance_rate",
    "interim_rate",
    "balance_rate",
]

COLLECTION_RELATED_DISPLAY_FIELDS = [
    "collection_status",
    "collection_schedules",
]

BASELINE_PROJECT_FIELDS = [
    "project_name",
    "customer_name",
    "owner_name",
]

STATUS_RELATED_DISPLAY_FIELDS = [
    "contract_status",
    "collection_status",
    "inspection_status",
    "sales_stage",
]

PROJECT_FIELD_FAMILIES = {
    "date": DATE_RELATED_DISPLAY_FIELDS,
    "amount": AMOUNT_RELATED_DISPLAY_FIELDS,
    "collection": COLLECTION_RELATED_DISPLAY_FIELDS
    + [
        "advance_due_date",
        "interim_due_date",
        "balance_due_date",
        "advance_amount",
        "interim_amount",
        "balance_amount",
    ],
    "status": STATUS_RELATED_DISPLAY_FIELDS,
}

@dataclass
class SalesGraphState:
    user_message: str
    thread_id: str
    planning_context: dict[str, Any]
    tools: list[object]
    meaning_frame: dict[str, Any] = field(default_factory=dict)
    schema_frame: dict[str, Any] = field(default_factory=dict)
    semantic_state: dict[str, Any] = field(default_factory=dict)
    semantic_frame: dict[str, Any] = field(default_factory=dict)
    intent_frame: dict[str, Any] = field(default_factory=dict)
    slot_frame: dict[str, Any] = field(default_factory=dict)
    project_reference_frame: dict[str, Any] = field(default_factory=dict)
    temporal_frame: dict[str, Any] = field(default_factory=dict)
    date_basis_resolution: dict[str, Any] = field(default_factory=dict)
    capability_review: dict[str, Any] = field(default_factory=dict)
    planner_critique: dict[str, Any] = field(default_factory=dict)
    relation_hypotheses: list[dict[str, Any]] = field(default_factory=list)
    replan_attempts: int = 0
    decision: SalesExecutionPlan | None = None
    selected_tools: list[object] = field(default_factory=list)
    execution_mode: str | None = None
    temporal_scope: dict[str, Any] = field(default_factory=dict)
    query_spec: dict[str, Any] = field(default_factory=dict)
    lookup_spec: dict[str, Any] = field(default_factory=dict)
    group_spec: dict[str, Any] = field(default_factory=dict)
    requirement_spec: dict[str, Any] = field(default_factory=dict)
    result_descriptor: dict[str, Any] = field(default_factory=dict)
    sufficiency_decision: dict[str, Any] = field(default_factory=dict)
    sufficiency_retrieval_attempts: int = 0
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
        self.capability_reviewer = SalesCapabilityReviewer(llm)
        self.plan_critic = SalesSemanticPlanCritic(llm)
        self.slot_extractor = SalesSlotExtractor(llm)
        self.project_reference_interpreter = SalesProjectReferenceInterpreter(llm)
        self.requirement_extractor = RequirementExtractor()
        self.result_descriptor_builder = ResultDescriptorBuilder()
        self.sufficiency_evaluator = SufficiencyEvaluator()
        self.temporal_resolver = SalesTemporalResolver()
        self.schema_linker = SalesSchemaLinker()
        self.temporal_interpreter = SalesTemporalInterpreter(
            llm,
            resolver=self.temporal_resolver,
        )
        self.response_builder = SalesResponseMessageBuilder(llm)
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
        builder.add_node("link_schema", self.link_schema)
        builder.add_node("understand_question", self.understand_question)
        builder.add_node("canonicalize_semantic_intent", self.canonicalize_semantic_intent)
        builder.add_node("extract_sales_slots", self.extract_sales_slots)
        builder.add_node("apply_clarification_context", self.apply_clarification_context)
        builder.add_node("detect_project_reference", self.detect_project_reference)
        builder.add_node("interpret_temporal_scope", self.interpret_temporal_scope)
        builder.add_node("resolve_date_basis", self.resolve_date_basis)
        builder.add_node("review_capability", self.review_capability)
        builder.add_node("critique_semantic_plan", self.critique_semantic_plan)
        builder.add_node("replan_with_expansion", self.replan_with_expansion)
        builder.add_node("build_clarification_if_needed", self.build_clarification_if_needed)
        builder.add_node("map_semantic_intent", self.map_semantic_intent)
        builder.add_node("resolve_project_reference", self.resolve_project_reference)
        builder.add_node("validate_project_reference", self.validate_project_reference)
        builder.add_node("validate_execution_plan", self.validate_execution_plan)
        builder.add_node("plan_sales_query", self.plan_sales_query)
        builder.add_node("apply_required_slot_policy", self.apply_required_slot_policy)
        builder.add_node("merge_previous_scope", self.merge_previous_scope)
        builder.add_node("build_requirement_spec", self.build_requirement_spec)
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
        builder.add_node("build_result_descriptor", self.build_result_descriptor)
        builder.add_node("evaluate_information_sufficiency", self.evaluate_information_sufficiency)
        builder.add_node(
            "apply_information_sufficiency_decision",
            self.apply_information_sufficiency_decision,
        )
        builder.add_node("build_response_message", self.build_response_message)
        builder.add_node("finalize_state_response", self.finalize_state_response)

        builder.add_edge(START, "ingest_context")
        builder.add_edge("ingest_context", "link_schema")
        builder.add_edge("link_schema", "understand_question")
        builder.add_edge("understand_question", "canonicalize_semantic_intent")
        builder.add_edge("canonicalize_semantic_intent", "extract_sales_slots")
        builder.add_edge("extract_sales_slots", "apply_clarification_context")
        builder.add_edge("apply_clarification_context", "detect_project_reference")
        builder.add_edge("detect_project_reference", "interpret_temporal_scope")
        builder.add_edge("interpret_temporal_scope", "resolve_date_basis")
        builder.add_edge("resolve_date_basis", "review_capability")
        builder.add_edge("review_capability", "critique_semantic_plan")
        builder.add_conditional_edges(
            "critique_semantic_plan",
            self._route_semantic_critique,
            {
                "continue": "build_clarification_if_needed",
                "replan": "replan_with_expansion",
                "clarify": "build_clarification_if_needed",
            },
        )
        builder.add_edge("replan_with_expansion", "critique_semantic_plan")
        builder.add_edge("build_clarification_if_needed", "map_semantic_intent")
        builder.add_edge("map_semantic_intent", "resolve_project_reference")
        builder.add_edge("resolve_project_reference", "validate_project_reference")
        builder.add_edge("validate_project_reference", "validate_execution_plan")
        builder.add_edge("validate_execution_plan", "plan_sales_query")
        builder.add_edge("plan_sales_query", "apply_required_slot_policy")
        builder.add_edge("apply_required_slot_policy", "merge_previous_scope")
        builder.add_edge("merge_previous_scope", "build_requirement_spec")
        builder.add_conditional_edges(
            "build_requirement_spec",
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
        builder.add_node("compose_capability_result", self.compose_capability_result)
        builder.add_edge("aggregate_result", "build_result_descriptor")
        builder.add_edge("build_result_descriptor", "compose_capability_result")
        builder.add_edge("compose_capability_result", "evaluate_information_sufficiency")
        builder.add_edge(
            "evaluate_information_sufficiency",
            "apply_information_sufficiency_decision",
        )
        builder.add_conditional_edges(
            "apply_information_sufficiency_decision",
            self._route_information_sufficiency,
            {
                "continue": "build_response_message",
                "retry_retrieval": "select_execution_target",
                "clarification": "clarification_response",
                "unsupported": "unsupported_response",
            },
        )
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

    def _route_information_sufficiency(self, state: SalesGraphState) -> str:
        decision = state.decision
        sufficiency = dict(state.sufficiency_decision or {})
        applied_action = str(sufficiency.get("applied_action") or "")
        if applied_action == "retry_retrieval":
            return "retry_retrieval"
        if decision is not None and decision.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            return "clarification"
        if decision is not None and decision.status == SalesPlanStatus.UNSUPPORTED:
            return "unsupported"
        return "continue"

    def _route_semantic_critique(self, state: SalesGraphState) -> str:
        critique = dict(state.planner_critique or {})
        recommended_action = str(critique.get("recommended_action") or "continue")
        if recommended_action == "replan_candidate" and state.replan_attempts < 1:
            return "replan"
        if recommended_action == "clarify":
            return "clarify"
        return "continue"

    @staticmethod
    def _should_preserve_clarification(state: SalesGraphState) -> bool:
        decision = state.decision
        if decision is None:
            return False
        if decision.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            return True

        intent_frame = dict(state.intent_frame or {})
        capability_review = dict(state.capability_review or {})
        planner_critique = dict(state.planner_critique or {})

        if intent_frame.get("intent") == "clarification":
            return True
        if capability_review.get("status") == "needs_clarification":
            return True
        if str(planner_critique.get("recommended_action") or "") == "clarify":
            return True
        if list(capability_review.get("missing_information") or []):
            return True
        if list(planner_critique.get("missing_evidence") or []):
            return True
        if decision.clarification_question or list(decision.missing_information or []):
            return True
        return False


    async def build_clarification_response(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-check-plan",
            input_data={
                "decision_status": state.decision.status.value if state.decision else None,
                "decision_reason": state.decision.reason if state.decision else None,
                "requirement_spec": dict(state.requirement_spec or {}),
            },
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
            input_data={
                "decision_status": state.decision.status.value if state.decision else None,
                "decision_reason": state.decision.reason if state.decision else None,
                "requirement_spec": dict(state.requirement_spec or {}),
                "capability_review": dict(state.capability_review or {}),
            },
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
                    "title": "현재 처리하기 어려운 요청",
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

            if decision.intent == SalesExecutionIntent.PROJECT_LIST and reference_mode == "related_projects":
                trace.update(
                    output={
                        "validated": True,
                        "delegated_to_planner": True,
                        "applied_keyword": (decision.arguments or {}).get("keyword"),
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
            if self._should_preserve_clarification(state):
                trace.update(
                    output={
                        "status": state.decision.status.value if state.decision else None,
                        "tool_name": state.decision.tool_name.value if state.decision and state.decision.tool_name else None,
                        "arguments": state.decision.arguments if state.decision else {},
                        "missing_information": state.decision.missing_information if state.decision else [],
                        "reason": state.decision.reason if state.decision else None,
                        "blocked_by_clarification_guard": True,
                    }
                )
                return state
            state.decision = self.execution_validator.validate(
                state.decision,
                user_message=state.user_message,
            )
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

    async def link_schema(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-link-schema",
            input_data={"message": state.user_message},
            metadata={
                "component": "sales-schema-linker",
                "thread_id": state.thread_id,
            },
            tags=["sales", "schema-linker"],
        ) as trace:
            state.schema_frame = self.schema_linker.link(
                state.user_message,
                state.planning_context,
            )
            state.planning_context = {
                **dict(state.planning_context or {}),
                "schema_linking": state.schema_frame,
            }
            trace.update(output=state.schema_frame)
        return state

    async def understand_question(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-understand-question",
            input_data={"message": state.user_message},
            metadata={
                "component": "sales-question-understanding",
                "thread_id": state.thread_id,
            },
            tags=["sales", "understanding"],
        ) as trace:
            meaning_frame = await self.intent_planner.plan(
                state.user_message,
                state.planning_context,
            )

            state.meaning_frame = meaning_frame.model_dump()
            trace.update(output=state.meaning_frame)

        return state

    async def canonicalize_semantic_intent(self, state: SalesGraphState) -> SalesGraphState:
        with trace_step(
            name="sales-canonicalize-semantic-intent",
            input_data={"meaning_frame": dict(state.meaning_frame or {})},
            metadata={
                "component": "sales-semantic-canonicalizer",
                "thread_id": state.thread_id,
            },
            tags=["sales", "semantic-canonicalizer"],
        ) as trace:
            intent_plan = canonicalize_sales_intent_plan(state.meaning_frame or {})
            state.intent_frame = intent_plan.model_dump()
            state.intent_frame = self._reconcile_schema_linking(
                state.intent_frame,
                state.schema_frame,
            )
            trace.update(output=state.intent_frame)

        return state

    @staticmethod
    def _reconcile_schema_linking(
        intent_frame: dict[str, Any],
        schema_frame: dict[str, Any],
    ) -> dict[str, Any]:
        reconciled = dict(intent_frame or {})
        candidates = list((schema_frame or {}).get("candidates") or [])
        strong_amounts = [
            candidate
            for candidate in candidates
            if candidate.get("kind") == "amount"
            and float(candidate.get("confidence") or 0) >= 0.9
            and candidate.get("field")
        ]
        if not strong_amounts:
            if schema_frame:
                reconciled["schema_linking"] = schema_frame
            return reconciled

        amount = strong_amounts[0]
        field = amount.get("field")
        metric = amount.get("metric") or field
        operation_hints = dict((schema_frame or {}).get("operation_hints") or {})
        has_aggregate_hint = operation_hints.get("aggregate") is True

        aggregation_frame = dict(reconciled.get("aggregation_frame") or {})
        field_frame = dict(reconciled.get("field_frame") or {})
        fields = list(field_frame.get("fields") or field_frame.get("requested_fields") or [])
        has_project_target = any(
            field_frame.get(key) not in (None, "", [])
            for key in ("project_name", "project_name_candidate", "project_id")
        )
        if has_aggregate_hint and not has_project_target and field:
            original_metric = aggregation_frame.get("metric")
            if original_metric not in (None, "", [], metric):
                aggregation_frame["original_metric"] = original_metric
            aggregation_frame.setdefault("function", operation_hints.get("aggregation") or "sum")
            aggregation_frame["metric"] = metric
            aggregation_frame["schema_promoted"] = True
            aggregation_frame["schema_promote_reason"] = (
                "Aggregate wording with an amount field means a summary metric, not a single project field."
            )
            reconciled["aggregation_frame"] = aggregation_frame
            reconciled["operation_frame"] = {"type": "aggregate"}
            reconciled["subject_frame"] = {"entity": "project", "granularity": "summary"}
            reconciled["response_shape"] = "summary"
            reconciled["intent"] = "summary"
            reconciled["response_mode"] = "summary"
            if fields:
                field_frame["fields"] = []
                field_frame["schema_promoted"] = True
                reconciled["field_frame"] = field_frame

        if aggregation_frame.get("metric") not in (None, "", [], metric):
            aggregation_frame["original_metric"] = aggregation_frame.get("metric")
            aggregation_frame["metric"] = metric
            aggregation_frame["schema_reconciled"] = True
            aggregation_frame["schema_reconcile_reason"] = (
                "Strong schema evidence from the user phrase points to a different amount field."
            )
            reconciled["aggregation_frame"] = aggregation_frame

        ordering_frame = dict(reconciled.get("ordering_frame") or {})
        if ordering_frame.get("field") == "business_amount" and field != "business_amount":
            ordering_frame["original_field"] = ordering_frame.get("field")
            ordering_frame["field"] = field
            ordering_frame["schema_reconciled"] = True
            reconciled["ordering_frame"] = ordering_frame

        if fields and "business_amount" in fields and field != "business_amount":
            field_frame["fields"] = [field if item == "business_amount" else item for item in fields]
            field_frame["schema_reconciled"] = True
            reconciled["field_frame"] = field_frame

        reconciled["schema_linking"] = schema_frame
        return reconciled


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

            state.slot_frame = self._merge_intent_understanding_into_slot_frame(
                intent_frame=state.intent_frame,
                slot_frame=slot_plan.model_dump(),
            )
            trace.update(output=state.slot_frame)

        return state

    @staticmethod
    def _merge_intent_understanding_into_slot_frame(
        *,
        intent_frame: dict[str, Any] | None,
        slot_frame: dict[str, Any] | None,
    ) -> dict[str, Any]:
        intent_frame = dict(intent_frame or {})
        slot_frame = dict(slot_frame or {})
        filters = dict(slot_frame.get("filters") or {})
        temporal_scope = dict(slot_frame.get("temporal_scope") or {})

        event_frame = dict(intent_frame.get("event_frame") or {})
        event_filters = dict(
            event_frame.get("status_filter")
            or event_frame.get("filters")
            or {}
        )
        for key, value in event_filters.items():
            if value not in (None, "", []) and filters.get(key) in (None, "", []):
                filters[key] = value

        event_date_basis = event_frame.get("date_basis")
        if event_date_basis not in (None, "", []) and slot_frame.get("date_basis") in (None, "", []):
            slot_frame["date_basis"] = event_date_basis

        ordering_frame = dict(intent_frame.get("ordering_frame") or {})
        ranking_frame = dict(intent_frame.get("ranking_frame") or {})
        ranking_date_basis = ranking_frame.get("date_basis")
        if ranking_date_basis not in (None, "", []) and slot_frame.get("date_basis") in (None, "", []):
            slot_frame["date_basis"] = ranking_date_basis
        ordering_top = ordering_frame.get("top") or ranking_frame.get("top")
        if ordering_top not in (None, "", []) and slot_frame.get("top") in (None, "", []):
            slot_frame["top"] = ordering_top
        ordering_direction = (
            ordering_frame.get("direction")
            or ordering_frame.get("sort_direction")
            or ranking_frame.get("sort_direction")
        )
        if (
            ordering_direction not in (None, "", [])
            and slot_frame.get("sort_direction") in (None, "", [])
        ):
            slot_frame["sort_direction"] = ordering_direction
        sort_field = (
            ordering_frame.get("field")
            or ordering_frame.get("sort_field")
            or ranking_frame.get("sort_field")
            or ranking_frame.get("rank_field")
        )
        if sort_field not in (None, "", []) and slot_frame.get("sort_field") in (None, "", []):
            slot_frame["sort_field"] = sort_field

        aggregation_frame = dict(intent_frame.get("aggregation_frame") or {})
        aggregation_metric = aggregation_frame.get("metric") or aggregation_frame.get("measure")
        aggregation_function = aggregation_frame.get("function") or aggregation_frame.get("aggregation")
        if aggregation_metric not in (None, "", []) and slot_frame.get("metric") in (None, "", []):
            slot_frame["metric"] = aggregation_metric
        if aggregation_function not in (None, "", []) and slot_frame.get("aggregation") in (None, "", []):
            slot_frame["aggregation"] = aggregation_function
        if aggregation_frame.get("schema_reconciled"):
            slot_frame["schema_reconciled"] = True
            slot_frame["schema_reconcile_reason"] = aggregation_frame.get("schema_reconcile_reason")

        temporal_semantics = dict(intent_frame.get("temporal_semantics") or {})
        temporal_kind = str(temporal_semantics.get("kind") or "").strip().casefold()
        if temporal_kind == "as_of":
            date_to = (
                temporal_semantics.get("date_to")
                or temporal_semantics.get("as_of_date")
                or temporal_semantics.get("anchor_date")
            )
            if date_to not in (None, "", []):
                temporal_scope.pop("date_from", None)
                temporal_scope.pop("period", None)
                temporal_scope.pop("within_days", None)
                temporal_scope["date_to"] = str(date_to)[:10]
                if temporal_semantics.get("label") not in (None, "", []):
                    temporal_scope["period_label"] = temporal_semantics.get("label")
        elif temporal_kind == "range":
            for key in ("date_from", "date_to", "period", "within_days", "period_label", "all_time"):
                value = temporal_semantics.get(key)
                if value not in (None, "", []) and temporal_scope.get(key) in (None, "", []):
                    temporal_scope[key] = value

        slot_frame["filters"] = filters
        slot_frame["temporal_scope"] = temporal_scope
        return slot_frame

    async def apply_clarification_context(self, state: SalesGraphState) -> SalesGraphState:
        clarification = dict(state.planning_context.get("clarification_context") or {})
        confirmed_arguments = dict(clarification.get("arguments") or {})
        if not confirmed_arguments:
            return state

        slot_frame = dict(state.slot_frame or {})
        filters = dict(slot_frame.get("filters") or {})
        temporal_scope = dict(slot_frame.get("temporal_scope") or {})

        filter_keys = {
            "sales_stage",
            "contract_status",
            "collection_status",
            "inspection_status",
            "owner_name",
            "department",
            "priority",
            "installment_type",
            "uncollected_only",
            "business_amount_min",
            "business_amount_max",
            "keyword",
            "project_id",
            "project_name",
        }
        temporal_keys = {"date_from", "date_to", "period", "within_days", "period_label", "all_time"}
        slot_keys = {
            "group_by",
            "group_date_field",
            "requested_fields",
            "aggregation",
            "metric",
            "date_basis",
            "collection_state",
            "top",
            "sort_field",
            "sort_direction",
        }

        for key, value in confirmed_arguments.items():
            if value in (None, "", []):
                continue
            if key in filter_keys:
                filters[key] = value
            elif key in temporal_keys:
                if key in {"date_from", "date_to"}:
                    temporal_scope.pop("period", None)
                    temporal_scope.pop("within_days", None)
                    if (
                        key == "date_to"
                        and "date_from" not in confirmed_arguments
                        and self._is_as_of_ranked_context(
                            clarification=clarification,
                            arguments=confirmed_arguments,
                        )
                    ):
                        temporal_scope.pop("date_from", None)
                elif key == "all_time":
                    temporal_scope.pop("date_from", None)
                    temporal_scope.pop("date_to", None)
                    temporal_scope.pop("period", None)
                    temporal_scope.pop("within_days", None)
                elif key in {"period", "within_days"}:
                    temporal_scope.pop("date_from", None)
                    temporal_scope.pop("date_to", None)
                temporal_scope[key] = value
            elif key == "date_field":
                slot_frame["date_basis"] = value
                installment_type, _ = resolve_date_field_binding(value)
                if installment_type is not None and is_uncollected_state(
                    slot_frame.get("collection_state")
                ):
                    filters.setdefault("installment_type", installment_type.value)
                    if slot_frame.get("metric") in (None, "", [], "collection_amount"):
                        slot_frame["metric"] = amount_metric_for_installment(
                            installment_type.value
                        )
                    if slot_frame.get("aggregation") in (None, "", []):
                        slot_frame["aggregation"] = "sum"
            elif key in slot_keys:
                slot_frame[key] = value

        collection_filters = collection_filters_for_state(slot_frame.get("collection_state"))
        for key, value in collection_filters.items():
            filters.setdefault(key, value)

        expected_slot = str(clarification.get("expected_slot") or "").strip()
        clarification_answer = str(clarification.get("answer") or "").strip()
        if (
            expected_slot in {"temporal", "list_scope"}
            and clarification_answer
            and temporal_scope
        ):
            slot_frame["temporal_hint"] = clarification_answer

        slot_frame["filters"] = filters
        slot_frame["temporal_scope"] = temporal_scope
        state.slot_frame = slot_frame

        with trace_step(
            name="sales-apply-clarification-context",
            input_data={"clarification_context": clarification},
            metadata={
                "component": "sales-clarification-context",
                "thread_id": state.thread_id,
                "argument_keys": sorted(confirmed_arguments.keys()),
            },
            tags=["sales", "clarification-context"],
        ) as trace:
            trace.update(output=slot_frame)

        return state

    @staticmethod
    def _is_as_of_ranked_context(
        *,
        clarification: dict[str, Any] | None,
        arguments: dict[str, Any] | None,
    ) -> bool:
        clarification = dict(clarification or {})
        arguments = dict(arguments or {})
        answer = "".join(str(clarification.get("answer") or "").split()).casefold()
        has_rank_signal = any(
            cue in answer
            for cue in ("\ucd5c\uadfc", "\ucd5c\uc2e0", "latest", "recent")
        )
        has_current_anchor = any(
            cue in answer
            for cue in (
                "\uc624\ub298\uae30\uc900",
                "\ud604\uc7ac\uae30\uc900",
                "\uc9c0\uae08\uae30\uc900",
                "\uc624\ub298",
                "\ud604\uc7ac",
                "\uc9c0\uae08",
                "today",
                "current",
            )
        )
        sort_direction = str(arguments.get("sort_direction") or "").casefold()
        has_rank_limit = arguments.get("top") not in (None, "", [])
        return has_current_anchor and (
            has_rank_signal
            or (has_rank_limit and sort_direction == "desc")
        )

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
        clarification = dict(state.planning_context.get("clarification_context") or {})
        expected_slot = str(clarification.get("expected_slot") or "").strip()
        clarified_temporal = bool(
            expected_slot in {"temporal", "list_scope"}
            and any(
                temporal_scope.get(key) not in (None, "", [])
                for key in ("period", "date_from", "date_to", "within_days", "all_time")
            )
        )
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
                "clarified_temporal": clarified_temporal,
            },
            tags=["sales", "temporal-interpreter"],
        ) as trace:
            if clarified_temporal:
                resolved = self.temporal_resolver.resolve(temporal_scope)
                interpreted = {
                    "temporal_scope": resolved,
                    "raw_expression": temporal_hint,
                    "display_label": resolved.get("period_label"),
                    "confidence": 1.0,
                    "reason": "Using temporal scope confirmed through clarification.",
                    "needs_clarification": False,
                    "clarification_question": None,
                }
            else:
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
                    "all_time": resolved.get("all_time"),
                    "temporal_scope": resolved,
                }
            )
        return state

    async def resolve_date_basis(self, state: SalesGraphState) -> SalesGraphState:
        slot_frame = dict(state.slot_frame or {})
        temporal_scope = dict(slot_frame.get("temporal_scope") or {})
        date_basis = str(slot_frame.get("date_basis") or "").strip()
        date_basis_type = classify_date_basis(date_basis)
        available_fields = self._available_sales_fields(state.planning_context)

        resolution: dict[str, Any] = {
            "input_date_basis": date_basis or None,
            "date_basis_type": date_basis_type,
            "available_fields": sorted(available_fields),
            "resolution_mode": "none",
            "resolved_date_field": None,
            "preferred_tool": None,
            "candidate_date_fields": [],
            "needs_user_input": False,
            "reason": "No explicit date basis was provided.",
        }

        with trace_step(
            name="sales-resolve-date-basis",
            input_data={
                "date_basis": date_basis or None,
                "date_basis_type": date_basis_type,
                "collection_state": slot_frame.get("collection_state"),
                "metric": slot_frame.get("metric"),
                "requested_fields": list(slot_frame.get("requested_fields") or []),
            },
            metadata={
                "component": "sales-date-basis-resolver",
                "thread_id": state.thread_id,
            },
            tags=["sales", "date-basis", "resolution"],
        ) as trace:
            if not date_basis:
                pass
            elif is_executable_date_field(date_basis):
                resolution["resolved_date_field"] = (
                    date_basis
                    if not available_fields or date_basis in available_fields
                    else None
                )
                resolution["resolution_mode"] = (
                    "direct_column"
                    if resolution["resolved_date_field"]
                    else "unavailable_column"
                )
                resolution["needs_user_input"] = resolution["resolved_date_field"] is None
                resolution["reason"] = (
                    f"'{date_basis}' is an executable schema field."
                    if resolution["resolved_date_field"]
                    else f"'{date_basis}' is executable in principle but is not available in the current schema."
                )
            elif is_semantic_only_date_basis(date_basis):
                if date_basis == "collection_due":
                    resolution["resolution_mode"] = "tool_route"
                    resolution["preferred_tool"] = SalesToolName.COLLECTION_DUE.value
                    resolution["candidate_date_fields"] = [
                        field
                        for field in (
                            "advance_due_date",
                            "interim_due_date",
                            "balance_due_date",
                        )
                        if field in available_fields
                    ]
                    resolution["reason"] = (
                        "'collection_due' is a semantic basis spanning installment due schedules, "
                        "so it should route to the dedicated collection-due tool instead of a single date column."
                    )
                else:
                    resolution["resolution_mode"] = "semantic_unresolved"
                    resolution["needs_user_input"] = True
                    resolution["reason"] = (
                        f"'{date_basis}' is semantic but has no executable resolution path yet."
                    )
            else:
                resolution["resolution_mode"] = "unknown_basis"
                resolution["needs_user_input"] = True
                resolution["reason"] = (
                    f"'{date_basis}' could not be matched to a known executable field or semantic basis."
                )

            temporal_scope["date_basis_type"] = date_basis_type
            temporal_scope = self._apply_collection_temporal_defaults(
                slot_frame,
                temporal_scope,
                resolution,
            )
            slot_frame["temporal_scope"] = temporal_scope
            slot_frame["date_basis_resolution"] = resolution
            state.slot_frame = slot_frame
            state.date_basis_resolution = resolution
            trace.update(output=resolution)
        return state

    def _apply_collection_temporal_defaults(
        self,
        slot_frame: dict[str, Any],
        temporal_scope: dict[str, Any],
        date_basis_resolution: dict[str, Any],
    ) -> dict[str, Any]:
        updated = dict(temporal_scope or {})
        if any(
            updated.get(key) not in (None, "", [], False)
            for key in ("date_from", "date_to", "period", "within_days", "all_time")
        ):
            return updated

        collection_state = str(slot_frame.get("collection_state") or "").strip()
        has_uncollected_filter = bool(
            (slot_frame.get("filters") or {}).get("uncollected_only")
        )
        has_date_basis = any(
            value not in (None, "", [])
            for value in (
                slot_frame.get("date_basis"),
                date_basis_resolution.get("resolved_date_field"),
                date_basis_resolution.get("preferred_tool"),
            )
        )
        if collection_state != "overdue" or not has_uncollected_filter or not has_date_basis:
            return updated

        today = self.temporal_resolver._today().isoformat()
        updated["date_to"] = today
        updated["period_label"] = f"~{today}"
        updated["inferred_from_collection_state"] = "overdue"
        return updated

    async def review_capability(self, state: SalesGraphState) -> SalesGraphState:
        evidence = {
            "intent_frame": dict(state.intent_frame or {}),
            "slot_frame": dict(state.slot_frame or {}),
            "project_reference": dict(state.project_reference_frame or {}),
            "temporal_frame": dict(state.temporal_frame or {}),
            "date_basis_resolution": dict(state.date_basis_resolution or {}),
        }
        with trace_step(
            name="sales-review-capability",
            input_data={
                "message": state.user_message,
                "intent": (state.intent_frame or {}).get("intent"),
                "response_mode": (state.intent_frame or {}).get("response_mode"),
            },
            metadata={
                "component": "sales-capability-review",
                "thread_id": state.thread_id,
            },
            tags=["sales", "capability", "review"],
        ) as trace:
            state.semantic_state = self._build_canonical_semantic_state(state)
            deterministic_review = self._deterministic_capability_review(state)
            if deterministic_review is not None:
                state.capability_review = deterministic_review.model_dump()
                state.capability_review["fast_path"] = True
                trace.update(output=state.capability_review)
                return state

            review = await self.capability_reviewer.review(
                user_message=state.user_message,
                planning_context=state.planning_context,
                evidence=evidence,
            )
            if self._is_all_time_summary_metric(state) and self._mentions_date_basis_gap(
                list(review.missing_information or []) + [review.reason]
            ):
                review.status = "single"
                review.strategy = "standard_execution"
                review.missing_information = []
                review.clarification_question = None
                review.reason = (
                    "The user requested an all-time aggregate amount, so no date "
                    "basis is required before executing the summary."
                )
            if (
                review.status == "needs_clarification"
                and self._is_current_snapshot_summary_amount_metric(state)
                and self._mentions_basis_or_metric_gap(
                    list(review.missing_information or []) + [review.reason]
                )
            ):
                review.status = "single"
                review.strategy = "standard_execution"
                review.missing_information = []
                review.clarification_question = None
                review.reason = (
                    "The user already specified the aggregate amount metric, and no "
                    "date-scoped filter requires an additional basis."
                )
            if (
                review.status == "unsupported"
                and self._is_supported_standard_project_list(state)
            ):
                review.status = "single"
                review.strategy = "standard_execution"
                review.missing_information = []
                review.clarification_question = None
                review.reason = (
                    "The request can be executed as a standard project list query "
                    "using the resolved schema fields and filters."
                )
            state.capability_review = review.model_dump()
            trace.update(output=state.capability_review)
        return state

    def _deterministic_capability_review(
        self,
        state: SalesGraphState,
    ) -> SalesCapabilityReview | None:
        semantic_state = dict(state.semantic_state or {})
        intent_frame = {**dict(state.intent_frame or {}), **semantic_state}
        slot_frame = {**dict(state.slot_frame or {}), **semantic_state}
        date_basis_resolution = dict(state.date_basis_resolution or {})

        if date_basis_resolution.get("needs_user_input"):
            return None

        intent = str(intent_frame.get("intent") or "").strip()
        response_shape = str(intent_frame.get("response_shape") or "").strip()
        response_mode = str(intent_frame.get("response_mode") or "").strip()
        aggregation_frame = dict(intent_frame.get("aggregation_frame") or {})
        field_frame = dict(intent_frame.get("field_frame") or {})
        metric = str(
            slot_frame.get("metric")
            or aggregation_frame.get("metric")
            or aggregation_frame.get("measure")
            or ""
        ).strip()

        has_amount_summary_slots = SalesGraphRunner._has_executable_amount_summary(
            {
                "metric": metric,
                "aggregation": (
                    slot_frame.get("aggregation")
                    or aggregation_frame.get("function")
                    or aggregation_frame.get("aggregation")
                ),
            }
        )

        if (
            intent == "summary"
            or response_shape == "summary"
            or response_mode == "summary"
            or has_amount_summary_slots
        ):
            if metric in SUMMARY_COMPOSABLE_METRICS or metric.endswith("_amount"):
                return SalesCapabilityReview(
                    status="single",
                    strategy="standard_execution",
                    confidence=max(float(intent_frame.get("confidence") or 0.0), 0.85),
                    reason="The summary request matches declared sales summary capabilities.",
                )

        if self._is_supported_standard_project_list(state):
            return SalesCapabilityReview(
                status="single",
                strategy="standard_execution",
                confidence=max(float(intent_frame.get("confidence") or 0.0), 0.85),
                reason="The project list request has supported filters and date scope.",
            )

        if intent == "group_summary" or response_shape == "group_summary":
            group_by = slot_frame.get("group_by") or intent_frame.get("group_by")
            if group_by not in (None, "", []):
                return SalesCapabilityReview(
                    status="single",
                    strategy="standard_execution",
                    confidence=max(float(intent_frame.get("confidence") or 0.0), 0.85),
                    reason="The group summary request has a supported grouping dimension.",
                )

        if intent == "project_field" or response_shape == "project_field":
            project_name = (
                slot_frame.get("project_name_candidate")
                or field_frame.get("project_name")
                or field_frame.get("project_name_candidate")
            )
            requested_fields = (
                slot_frame.get("requested_fields")
                or field_frame.get("fields")
                or field_frame.get("requested_fields")
            )
            if project_name not in (None, "", []) and requested_fields:
                return SalesCapabilityReview(
                    status="single",
                    strategy="standard_execution",
                    confidence=max(float(intent_frame.get("confidence") or 0.0), 0.85),
                    reason="The project field request has both a target project and requested fields.",
                )

        return None

    @staticmethod
    def _is_supported_standard_project_list(state: SalesGraphState) -> bool:
        semantic_state = dict(state.semantic_state or {})
        intent_frame = {**dict(state.intent_frame or {}), **semantic_state}
        slot_frame = {**dict(state.slot_frame or {}), **semantic_state}
        filters = dict(
            semantic_state.get("filters")
            or intent_frame.get("filters")
            or slot_frame.get("filters")
            or {}
        )
        temporal_scope = dict(
            semantic_state.get("temporal_scope")
            or intent_frame.get("temporal_scope")
            or slot_frame.get("temporal_scope")
            or {}
        )
        date_basis_resolution = dict(state.date_basis_resolution or {})

        intent = intent_frame.get("intent")
        response_mode = intent_frame.get("response_mode") or intent_frame.get("answer_mode")
        if intent != "project_list" and response_mode != "list":
            return False

        if date_basis_resolution.get("needs_user_input"):
            return False

        resolved_date_field = date_basis_resolution.get("resolved_date_field")
        date_basis = intent_frame.get("date_basis") or slot_frame.get("date_basis")
        date_field = resolved_date_field or temporal_scope.get("date_field") or date_basis
        if date_field not in (None, "", []) and date_field not in EXECUTION_DATE_FIELDS:
            return False

        previous_arguments = dict(
            (state.planning_context or {})
            .get("previous_query_context", {})
            .get("arguments")
            or {}
        )
        has_previous_scope = bool(
            intent_frame.get("continue_previous_scope") is True
            and previous_arguments
        )
        supported_filter_fields = {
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
            "business_amount_min",
            "business_amount_max",
        }
        unsupported_filters = [
            field for field, value in filters.items()
            if value not in (None, "", []) and field not in supported_filter_fields
        ]
        if unsupported_filters:
            return False

        has_supported_scope = bool(
            filters
            or date_field
            or any(
                temporal_scope.get(key) not in (None, "", [])
                for key in ("date_from", "date_to", "period", "within_days", "all_time")
            )
            or has_previous_scope
        )
        return has_supported_scope

    async def critique_semantic_plan(self, state: SalesGraphState) -> SalesGraphState:
        intent_frame = dict(state.intent_frame or {})
        slot_frame = dict(state.slot_frame or {})
        project_reference = dict(state.project_reference_frame or {})
        temporal_frame = dict(state.temporal_frame or {})
        reference_mode = str(project_reference.get("reference_mode") or "")
        raw_project_phrase = str(
            project_reference.get("raw_project_phrase")
            or slot_frame.get("project_name_candidate")
            or ""
        ).strip()
        evidence = {
            "intent_frame": intent_frame,
            "slot_frame": slot_frame,
            "project_reference": project_reference,
            "temporal_frame": temporal_frame,
            "project_reference_phrase": raw_project_phrase,
            "date_basis": slot_frame.get("date_basis"),
            "date_basis_type": slot_frame.get("temporal_scope", {}).get("date_basis_type"),
            "date_basis_resolution": dict(state.date_basis_resolution or {}),
            "capability_review": dict(state.capability_review or {}),
            "requested_fields": list(slot_frame.get("requested_fields") or []),
            "replan_attempts": state.replan_attempts,
        }

        with trace_step(
            name="sales-critique-semantic-plan",
            input_data={
                "intent": intent_frame.get("intent"),
                "confidence": intent_frame.get("confidence"),
                "ambiguities": intent_frame.get("ambiguities") or [],
                "project_reference_mode": reference_mode,
                "project_reference_phrase": raw_project_phrase,
            },
            metadata={
                "component": "sales-plan-critique",
                "thread_id": state.thread_id,
                "replan_attempts": state.replan_attempts,
            },
            tags=["sales", "planner", "critique"],
        ) as trace:
            if self._can_skip_semantic_critique(state):
                state.relation_hypotheses = []
                state.planner_critique = {
                    "recommended_action": "continue",
                    "reasons": [
                        "Capability review accepted the complete semantic plan deterministically."
                    ],
                    "confidence": max(float(intent_frame.get("confidence") or 0.0), 0.85),
                    "project_reference_mode": reference_mode,
                    "project_reference_phrase": raw_project_phrase,
                    "requested_fields": list(slot_frame.get("requested_fields") or []),
                    "temporal_needs_clarification": bool(
                        temporal_frame.get("needs_clarification")
                    ),
                    "relation_hypotheses": [],
                    "missing_evidence": [],
                    "needs_user_input": False,
                    "needs_retrieval_expansion": False,
                    "fast_path": True,
                }
                intent_frame["critique_reason"] = state.planner_critique["reasons"][0]
                intent_frame["needs_replan"] = False
                intent_frame["relation_hypotheses"] = []
                state.intent_frame = intent_frame
                trace.update(output=state.planner_critique)
                return state

            critique = await self.plan_critic.critique(
                user_message=state.user_message,
                planning_context=state.planning_context,
                evidence=evidence,
            )
            relation_hypotheses = list(critique.relation_hypotheses or [])
            recommended_action = critique.decision
            if (
                recommended_action == "continue"
                and intent_frame.get("intent") == "clarification"
                and state.replan_attempts < 1
            ):
                recommended_action = "replan"
            if recommended_action == "replan" and state.replan_attempts >= 1:
                recommended_action = "clarify"
            if (
                recommended_action == "clarify"
                and self._is_all_time_summary_metric(state)
                and self._mentions_date_basis_gap(
                    list(critique.missing_evidence or []) + [critique.reason]
                )
            ):
                recommended_action = "continue"
                critique.needs_user_input = False
                critique.missing_evidence = []
                critique.reason = (
                    "The all-time aggregate amount request already has a complete "
                    "temporal scope."
                )
            if (
                recommended_action == "clarify"
                and self._is_current_snapshot_summary_amount_metric(state)
                and self._mentions_basis_or_metric_gap(
                    list(critique.missing_evidence or []) + [critique.reason]
                )
            ):
                recommended_action = "continue"
                critique.needs_user_input = False
                critique.missing_evidence = []
                critique.reason = (
                    "The aggregate amount metric is already grounded by schema "
                    "evidence from the user request."
                )

            state.relation_hypotheses = relation_hypotheses
            state.planner_critique = {
                "recommended_action": (
                    "replan_candidate" if recommended_action == "replan" else recommended_action
                ),
                "reasons": [critique.reason],
                "confidence": critique.confidence,
                "project_reference_mode": reference_mode,
                "project_reference_phrase": raw_project_phrase,
                "requested_fields": list(slot_frame.get("requested_fields") or []),
                "temporal_needs_clarification": bool(
                    temporal_frame.get("needs_clarification")
                ),
                "relation_hypotheses": relation_hypotheses,
                "missing_evidence": list(critique.missing_evidence or []),
                "needs_user_input": critique.needs_user_input,
                "needs_retrieval_expansion": critique.needs_retrieval_expansion,
            }

            if recommended_action == "clarify":
                intent_frame["intent"] = "clarification"
                intent_frame["response_mode"] = "clarification"
                intent_frame["ambiguities"] = list(
                    dict.fromkeys(
                        list(intent_frame.get("ambiguities") or [])
                        + ["planner_critique"]
                        + list(critique.missing_evidence or [])
                    )
                )
                intent_frame["critique_reason"] = critique.reason
            else:
                intent_frame["critique_reason"] = critique.reason
                intent_frame["needs_replan"] = recommended_action == "replan"
            intent_frame["relation_hypotheses"] = relation_hypotheses
            state.intent_frame = intent_frame
            trace.update(output=state.planner_critique)
        return state

    @staticmethod
    def _can_skip_semantic_critique(state: SalesGraphState) -> bool:
        semantic_state = dict(state.semantic_state or {})
        intent_frame = {**dict(state.intent_frame or {}), **semantic_state}
        capability_review = dict(state.capability_review or {})
        temporal_frame = dict(state.temporal_frame or {})
        date_basis_resolution = dict(state.date_basis_resolution or {})

        return (
            capability_review.get("fast_path") is True
            and capability_review.get("status") == "single"
            and intent_frame.get("intent") != "clarification"
            and (
                not list(intent_frame.get("ambiguities") or [])
                or semantic_state.get("semantic_recovered") is True
            )
            and temporal_frame.get("needs_clarification") is not True
            and date_basis_resolution.get("needs_user_input") is not True
        )

    @staticmethod
    def _is_all_time_summary_metric(state: SalesGraphState) -> bool:
        intent_frame = dict(state.intent_frame or {})
        slot_frame = dict(state.slot_frame or {})
        temporal_frame = dict(state.temporal_frame or {})
        temporal_scope = dict(
            temporal_frame.get("temporal_scope")
            or slot_frame.get("temporal_scope")
            or {}
        )
        canonical_frame = self._build_canonical_semantic_state(state)
        state.semantic_state = canonical_frame
        aggregation_frame = dict(intent_frame.get("aggregation_frame") or {})
        metric = str(
            slot_frame.get("metric")
            or aggregation_frame.get("metric")
            or ""
        ).strip()
        return (
            temporal_scope.get("all_time") is True
            and intent_frame.get("intent") == "summary"
            and metric.endswith("_amount")
        )

    @staticmethod
    def _mentions_date_basis_gap(values: list[Any]) -> bool:
        text = " ".join(str(value or "").casefold() for value in values)
        return any(
            cue in text
            for cue in (
                "date basis",
                "date range",
                "period",
                "temporal",
                "날짜",
                "기간",
            )
        )

    @staticmethod
    def _is_current_snapshot_summary_amount_metric(state: SalesGraphState) -> bool:
        frame = {
            **dict(state.intent_frame or {}),
            **dict(state.slot_frame or {}),
            "temporal_scope": (
                dict((state.temporal_frame or {}).get("temporal_scope") or {})
                or dict((state.slot_frame or {}).get("temporal_scope") or {})
            ),
        }
        return SalesGraphRunner._is_current_snapshot_summary_amount_metric_frame(frame)

    @staticmethod
    def _is_current_snapshot_summary_amount_metric_frame(frame: dict[str, Any]) -> bool:
        aggregation_frame = dict(frame.get("aggregation_frame") or {})
        temporal_scope = dict(frame.get("temporal_scope") or {})
        metric = str(
            frame.get("metric")
            or aggregation_frame.get("metric")
            or aggregation_frame.get("measure")
            or ""
        ).strip()
        intent = str(frame.get("intent") or "").strip()
        response_shape = str(frame.get("response_shape") or "").strip()
        response_mode = str(frame.get("response_mode") or "").strip()
        has_date_scope = any(
            temporal_scope.get(key) not in (None, "", [], False)
            for key in ("date_from", "date_to", "period", "within_days")
        )
        return (
            (intent == "summary" or response_shape == "summary")
            and response_mode in {"", "summary", "clarification"}
            and metric.endswith("_amount")
            and not has_date_scope
        )

    @staticmethod
    def _mentions_basis_or_metric_gap(values: list[Any]) -> bool:
        text = " ".join(str(value or "").casefold() for value in values)
        return any(
            cue in text
            for cue in (
                "basis",
                "metric",
                "amount",
                "date basis",
                "period",
                "temporal",
                "planner_critique",
            )
        )

    def _build_canonical_semantic_state(
        self,
        state: SalesGraphState,
    ) -> dict[str, Any]:
        return build_canonical_sales_frame(
            intent_frame=dict(state.intent_frame or {}),
            slot_frame=dict(state.slot_frame or {}),
            project_reference_frame=dict(state.project_reference_frame or {}),
            temporal_frame=dict(state.temporal_frame or {}),
            date_basis_resolution=dict(state.date_basis_resolution or {}),
            capability_review=dict(state.capability_review or {}),
            planner_critique=dict(state.planner_critique or {}),
            relation_hypotheses=list(state.relation_hypotheses or []),
            replan_attempts=state.replan_attempts,
            planning_context=dict(state.planning_context or {}),
            user_message=state.user_message,
            today_iso=(
                self.temporal_resolver._today().isoformat()
                if getattr(self, "temporal_resolver", None) is not None
                else "2026-07-03"
            ),
            has_executable_amount_summary=self._has_executable_amount_summary,
            only_recoverable_ambiguities=self._only_recoverable_ambiguities,
        )

    @staticmethod
    def _only_recoverable_ambiguities(ambiguities: Any) -> bool:
        values = list(ambiguities or [])
        if not values:
            return True
        text = " ".join(str(value or "").casefold() for value in values)
        recoverable_cues = (
            "intent",
            "summary",
            "metric",
            "amount",
            "basis",
            "planner_critique",
        )
        return all(
            any(cue in str(value or "").casefold() for cue in recoverable_cues)
            for value in values
        ) or any(cue in text for cue in recoverable_cues)

    async def replan_with_expansion(self, state: SalesGraphState) -> SalesGraphState:
        critique = dict(state.planner_critique or {})
        project_reference = dict(state.project_reference_frame or {})
        slot_frame = dict(state.slot_frame or {})
        temporal_frame = dict(state.temporal_frame or {})
        augmented_context = {
            **dict(state.planning_context or {}),
            "planner_critique": critique,
            "replan_attempt": state.replan_attempts + 1,
            "relation_hypotheses": list(state.relation_hypotheses or []),
            "project_reference": {
                "reference_mode": project_reference.get("reference_mode"),
                "raw_project_phrase": project_reference.get("raw_project_phrase"),
                "anchor_terms": list(project_reference.get("anchor_terms") or []),
                "confidence": project_reference.get("confidence"),
                "reason": project_reference.get("reason"),
            },
            "slot_hints": {
                "project_name_candidate": slot_frame.get("project_name_candidate"),
                "requested_fields": list(slot_frame.get("requested_fields") or []),
                "date_field_basis": slot_frame.get("date_field_basis"),
            },
            "temporal_hints": {
                "needs_clarification": temporal_frame.get("needs_clarification"),
                "raw_expression": temporal_frame.get("raw_expression"),
                "temporal_scope": temporal_frame.get("temporal_scope"),
            },
            "replan_instruction": (
                "First interpretation was not sufficiently reliable. Re-evaluate whether "
                "this is a single-project detail request, a related-project listing request, "
                "or a summary/list query, using the extracted project phrase and relation cues."
            ),
        }

        with trace_step(
            name="sales-replan-with-expansion",
            input_data={
                "message": state.user_message,
                "planner_critique": critique,
                "relation_hypotheses": state.relation_hypotheses,
            },
            metadata={
                "component": "sales-replanner",
                "thread_id": state.thread_id,
                "replan_attempt": state.replan_attempts + 1,
            },
            tags=["sales", "planner", "replan"],
        ) as trace:
            try:
                replanned_meaning = await self.intent_planner.plan(
                    state.user_message,
                    augmented_context,
                )
            except Exception as exc:
                if not is_rate_limit_error(exc):
                    raise
                fallback_intent = dict(state.intent_frame or {})
                fallback_intent["needs_replan"] = False
                fallback_intent["replan_failed"] = True
                fallback_intent["replan_error_type"] = exc.__class__.__name__
                fallback_intent["replan_reason"] = critique.get("reasons") or []
                fallback_intent["relation_hypotheses"] = list(
                    state.relation_hypotheses or []
                )
                state.intent_frame = fallback_intent
                state.replan_attempts += 1
                state.planner_critique = {
                    **critique,
                    "recommended_action": "continue",
                    "replan_failed": True,
                    "replan_error_type": exc.__class__.__name__,
                }
                trace.update(output=state.intent_frame)
                return state
            updated_meaning = replanned_meaning.model_dump()
            updated_intent = canonicalize_sales_intent_plan(updated_meaning).model_dump()
            state.meaning_frame = updated_meaning
            updated_intent["replan_attempt"] = state.replan_attempts + 1
            updated_intent["original_intent"] = (state.intent_frame or {}).get("intent")
            updated_intent["original_confidence"] = (state.intent_frame or {}).get(
                "confidence"
            )
            updated_intent["replan_reason"] = critique.get("reasons") or []
            updated_intent["relation_hypotheses"] = list(state.relation_hypotheses or [])
            state.intent_frame = updated_intent
            state.replan_attempts += 1
            trace.update(output=updated_intent)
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
        canonical_frame = self._build_canonical_semantic_state(state)
        state.semantic_state = canonical_frame
        if canonical_frame.get("semantic_recovered"):
            intent_frame = {
                **dict(intent_frame),
                "intent": canonical_frame.get("intent"),
                "response_shape": canonical_frame.get("response_shape"),
                "response_mode": canonical_frame.get("response_mode"),
                "ambiguities": list(canonical_frame.get("ambiguities") or []),
            }
            state.intent_frame = intent_frame

        if temporal_frame.get("needs_clarification"):
            state.semantic_frame = {
                **canonical_frame,
                "intent": "clarification",
                "date_basis_resolution": dict(state.date_basis_resolution or {}),
                "capability_review": dict(state.capability_review or {}),
                "planner_critique": dict(state.planner_critique or {}),
                "relation_hypotheses": list(state.relation_hypotheses or []),
                "replan_attempts": state.replan_attempts,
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
        if (
            needs_clarification
            and self._is_current_snapshot_summary_amount_metric(state)
            and self._mentions_basis_or_metric_gap(
                list(intent_frame.get("ambiguities") or [])
                + [intent_frame.get("critique_reason")]
            )
        ):
            intent_frame = {
                **dict(intent_frame),
                "intent": "summary",
                "response_mode": "summary",
                "ambiguities": [],
            }
            state.intent_frame = intent_frame
            needs_clarification = False

        if not needs_clarification:
            state.semantic_frame = {
                **canonical_frame,
                "project_reference": dict(state.project_reference_frame or {}),
                "date_basis_resolution": dict(state.date_basis_resolution or {}),
                "capability_review": dict(state.capability_review or {}),
                "planner_critique": dict(state.planner_critique or {}),
                "relation_hypotheses": list(state.relation_hypotheses or []),
                "replan_attempts": state.replan_attempts,
                "temporal_scope": temporal_scope,
                "clarification_question": None,
                "clarification_options": [],
            }
            state.semantic_frame = force_ranked_row_list_frame(
                state.user_message,
                state.semantic_frame,
            )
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
                **canonical_frame,
                "project_reference": dict(state.project_reference_frame or {}),
                "date_basis_resolution": dict(state.date_basis_resolution or {}),
                "capability_review": dict(state.capability_review or {}),
                "planner_critique": dict(state.planner_critique or {}),
                "relation_hypotheses": list(state.relation_hypotheses or []),
                "replan_attempts": state.replan_attempts,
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
                    "date_basis_resolution": dict(state.date_basis_resolution or {}),
                    "capability_review": dict(state.capability_review or {}),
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
                expected_slot = (
                    (state.semantic_frame or {}).get("required_slot")
                    or self._infer_expected_slot(decision.missing_information)
                )
                slot_definition = SLOT_DEFINITIONS.get(expected_slot or "")
                response = self._clarification_response(
                    state.user_message,
                    decision,
                    expected_slot=expected_slot,
                    slot_metadata={
                        "name": slot_definition.name,
                        "description": slot_definition.description,
                        "examples": list(slot_definition.examples),
                    }
                    if slot_definition is not None
                    else None,
                )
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

    async def build_requirement_spec(self, state: SalesGraphState) -> SalesGraphState:
        requirement_spec = self.requirement_extractor.extract(
            decision=state.decision,
            intent_frame=dict(state.intent_frame or {}),
            slot_frame=dict(state.slot_frame or {}),
            project_reference_frame=dict(state.project_reference_frame or {}),
        )
        with trace_step(
            name="sales-build-requirement-spec",
            metadata={
                "component": "sales-requirement-spec",
                "thread_id": state.thread_id,
                "intent": requirement_spec.intent,
                "answer_mode": requirement_spec.answer_mode,
                "requirement_count": len(requirement_spec.requirements),
            },
            tags=["sales", "requirements"],
        ) as trace:
            state.requirement_spec = requirement_spec.model_dump()
            trace.update(output=state.requirement_spec)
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
        field_selection_reasons: dict[str, Any] = {}
        arguments = self._sanitize_tool_arguments(
            decision.tool_name if decision else None,
            arguments,
        )
        if decision is not None:
            decision.arguments = arguments
            state.decision = decision

        if (
            decision is not None
            and decision.intent == SalesExecutionIntent.PROJECT_LIST
            and decision.response_mode == SalesResponseMode.LIST
        ):
            baseline_fields = self._build_project_list_baseline_fields(
                arguments=arguments,
            )
            highlight_fields = self._build_project_list_highlight_fields(
                arguments=arguments,
            )
            recommended_fields = self._build_project_list_recommended_fields(
                arguments=arguments,
                baseline_fields=baseline_fields,
                highlight_fields=highlight_fields,
            )
            display_fields = self._build_project_list_display_fields(
                baseline_fields=baseline_fields,
                highlight_fields=highlight_fields,
                recommended_fields=recommended_fields,
            )
            field_selection_reasons = self._build_project_list_field_selection_reasons(
                arguments=arguments,
                baseline_fields=baseline_fields,
                highlight_fields=highlight_fields,
                recommended_fields=recommended_fields,
                display_fields=display_fields,
            )
            if baseline_fields:
                arguments["baseline_fields"] = baseline_fields
            if recommended_fields:
                arguments["recommended_fields"] = recommended_fields
            if display_fields:
                arguments["display_fields"] = display_fields
            if highlight_fields:
                arguments["highlight_fields"] = highlight_fields
            decision.arguments = arguments
            state.decision = decision

        query_spec = {
            "tool_name": decision.tool_name.value if decision and decision.tool_name else None,
            "intent": decision.intent.value if decision and decision.intent else None,
            "response_mode": (
                decision.response_mode.value if decision and decision.response_mode else None
            ),
            "arguments": arguments,
            "baseline_fields": list(arguments.get("baseline_fields") or []),
            "recommended_fields": list(arguments.get("recommended_fields") or []),
            "display_fields": list(arguments.get("display_fields") or []),
            "highlight_fields": list(arguments.get("highlight_fields") or []),
            "field_selection_reasons": field_selection_reasons,
            "has_keyword": bool(arguments.get("keyword")),
            "filter_keys": sorted(
                key
                for key, value in arguments.items()
                if key
                not in {
                    "keyword",
                    "group_by",
                    "group_date_field",
                    "baseline_fields",
                    "recommended_fields",
                    "display_fields",
                    "highlight_fields",
                    "field_selection_reasons",
                }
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
                "display_fields": query_spec["display_fields"],
                "field_selection_reasons": query_spec["field_selection_reasons"],
                "sort_field": arguments.get("sort_field"),
                "date_basis": arguments.get("date_basis"),
                "date_basis_type": classify_date_basis(arguments.get("date_basis")),
                "date_field": arguments.get("date_field"),
                "date_from": arguments.get("date_from"),
                "date_to": arguments.get("date_to"),
                "period": arguments.get("period"),
                "date_basis_resolution_mode": (
                    dict(state.date_basis_resolution or {}).get("resolution_mode")
                ),
                "date_basis_preferred_tool": (
                    dict(state.date_basis_resolution or {}).get("preferred_tool")
                ),
                "capability_status": dict(state.capability_review or {}).get("status"),
                "capability_strategy": dict(state.capability_review or {}).get("strategy"),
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
                "date_basis_type": classify_date_basis(arguments.get("date_basis")),
                "date_field": arguments.get("date_field"),
                "date_from": arguments.get("date_from"),
                "date_to": arguments.get("date_to"),
                "period": arguments.get("period"),
                "within_days": arguments.get("within_days"),
                "display_fields": state.query_spec.get("display_fields", []),
                "highlight_fields": state.query_spec.get("highlight_fields", []),
                "field_selection_reasons": state.query_spec.get("field_selection_reasons", {}),
                "sort_field": arguments.get("sort_field"),
                "date_basis_resolution_mode": (
                    dict(state.date_basis_resolution or {}).get("resolution_mode")
                ),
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

    async def build_result_descriptor(self, state: SalesGraphState) -> SalesGraphState:
        descriptor = self.result_descriptor_builder.build(
            structured=state.aggregated_result,
            query_arguments=(state.query_spec or {}).get("arguments") or {},
            tool_name=(state.query_spec or {}).get("tool_name"),
        )
        with trace_step(
            name="sales-build-result-descriptor",
            metadata={
                "component": "sales-result-descriptor",
                "thread_id": state.thread_id,
                "tool": descriptor.tool,
                "payload_type": descriptor.payload_type,
                "aggregation_level": descriptor.aggregation_level,
                "row_count": descriptor.row_count,
            },
            tags=["sales", "descriptor"],
        ) as trace:
            state.result_descriptor = descriptor.model_dump()
            if isinstance(state.aggregated_result, dict):
                payload = state.aggregated_result.get("payload")
                if isinstance(payload, dict):
                    data = payload.get("data")
                    if isinstance(data, dict):
                        data["result_descriptor"] = state.result_descriptor
            trace.update(output=state.result_descriptor)
        return state

    async def evaluate_information_sufficiency(self, state: SalesGraphState) -> SalesGraphState:
        requirement_spec = state.requirement_spec or {}
        result_descriptor = state.result_descriptor or {}
        decision = self.sufficiency_evaluator.evaluate(
            requirement_spec=requirement_spec,
            result_descriptor=result_descriptor,
        )
        with trace_step(
            name="sales-evaluate-information-sufficiency",
            metadata={
                "component": "sales-sufficiency-evaluator",
                "thread_id": state.thread_id,
                "status": decision.status,
                "sufficient": decision.sufficient,
                "recommended_tool": decision.recommended_tool,
            },
            tags=["sales", "sufficiency"],
        ) as trace:
            state.sufficiency_decision = decision.model_dump()
            if isinstance(state.aggregated_result, dict):
                payload = state.aggregated_result.get("payload")
                if isinstance(payload, dict):
                    data = payload.get("data")
                    if isinstance(data, dict):
                        data["requirement_spec"] = requirement_spec
                        data["information_sufficiency"] = state.sufficiency_decision
            trace.update(output=state.sufficiency_decision)
        return state

    async def apply_information_sufficiency_decision(
        self,
        state: SalesGraphState,
    ) -> SalesGraphState:
        decision = state.decision
        sufficiency = dict(state.sufficiency_decision or {})
        status = str(sufficiency.get("status") or "")

        with trace_step(
            name="sales-apply-information-sufficiency",
            metadata={
                "component": "sales-sufficiency-branch",
                "thread_id": state.thread_id,
                "status": status,
                "recommended_tool": sufficiency.get("recommended_tool"),
                "retrieval_attempts": state.sufficiency_retrieval_attempts,
            },
            tags=["sales", "sufficiency", "branch"],
        ) as trace:
            if decision is None or status == "sufficient":
                sufficiency["applied_action"] = "continue"
                state.sufficiency_decision = sufficiency
                trace.update(output=state.sufficiency_decision)
                return state

            if status == "unsupported":
                decision.status = SalesPlanStatus.UNSUPPORTED
                decision.reason = str(
                    sufficiency.get("reason")
                    or decision.reason
                    or "This request is not supported by the current information coverage."
                )
                state.decision = decision
                sufficiency["applied_action"] = "unsupported"
                state.sufficiency_decision = sufficiency
                trace.update(output=state.sufficiency_decision)
                return state

            if (
                status == "need_retrieval"
                and bool(sufficiency.get("recoverable_by_retrieval"))
                and state.sufficiency_retrieval_attempts < 1
                and self._apply_sufficiency_retrieval_plan(state, sufficiency)
            ):
                sufficiency["applied_action"] = "retry_retrieval"
                state.sufficiency_decision = sufficiency
                trace.update(output=state.sufficiency_decision)
                return state

            await self._apply_sufficiency_hitl(state, sufficiency)
            sufficiency["applied_action"] = "clarification"
            state.sufficiency_decision = sufficiency
            trace.update(output=state.sufficiency_decision)
        return state

    async def compose_capability_result(self, state: SalesGraphState) -> SalesGraphState:
        review = dict(state.capability_review or {})
        payload = (
            (state.aggregated_result or {}).get("payload")
            if isinstance(state.aggregated_result, dict)
            else None
        )
        data = payload.get("data") if isinstance(payload, dict) else None

        with trace_step(
            name="sales-compose-capability-result",
            metadata={
                "component": "sales-capability-composer",
                "thread_id": state.thread_id,
                "review_status": review.get("status"),
                "strategy": review.get("strategy"),
            },
            tags=["sales", "capability", "compose"],
        ) as trace:
            if not isinstance(data, dict):
                trace.update(output={"composed": False, "reason": "no_payload_data"})
                return state

            if review.get("strategy") != "summary_payload_compose":
                trace.update(output={"composed": False, "reason": "strategy_not_applicable"})
                return state

            metric_ids = [
                metric
                for metric in list(review.get("requested_metrics") or [])
                if metric in SUMMARY_COMPOSABLE_METRICS
            ]
            operator = str(review.get("compose_operator") or "none")
            if len(metric_ids) < 2 or operator == "none":
                trace.update(output={"composed": False, "reason": "insufficient_metric_plan"})
                return state

            components = []
            missing = []
            for metric_id in metric_ids:
                spec = SUMMARY_COMPOSABLE_METRICS[metric_id]
                value = data.get(spec["payload_key"])
                if value in (None, ""):
                    missing.append(metric_id)
                    continue
                try:
                    numeric_value = float(value)
                except (TypeError, ValueError):
                    missing.append(metric_id)
                    continue
                components.append(
                    {
                        "metric_id": metric_id,
                        "label": spec["label"],
                        "definition": spec.get("definition"),
                        "value": numeric_value,
                        "payload_key": spec["payload_key"],
                    }
                )

            if len(components) < 2:
                trace.update(
                    output={
                        "composed": False,
                        "reason": "missing_metric_values",
                        "missing": missing,
                    }
                )
                return state

            composed_value = None
            if operator == "sum":
                composed_value = sum(item["value"] for item in components)
            elif operator == "difference":
                composed_value = components[0]["value"] - components[1]["value"]
            elif operator == "ratio" and components[1]["value"] != 0:
                composed_value = components[0]["value"] / components[1]["value"]
            elif operator == "compare":
                composed_value = components[0]["value"] - components[1]["value"]

            data["composite_result"] = {
                "strategy": review.get("strategy"),
                "operator": operator,
                "requested_metrics": metric_ids,
                "components": components,
                "value": composed_value,
                "metric_definitions": {
                    metric_id: SUMMARY_COMPOSABLE_METRICS[metric_id].get("definition")
                    for metric_id in metric_ids
                    if metric_id in SUMMARY_COMPOSABLE_METRICS
                },
            }
            trace.update(output={"composed": True, "composite_result": data["composite_result"]})
        return state

    async def build_response_message(self, state: SalesGraphState) -> SalesGraphState:
        decision = state.decision
        response_message = None
        if self.response_builder is not None:
            try:
                response_message = await self.response_builder.build(
                    user_message=state.user_message,
                    planning_context=state.planning_context,
                    evidence={
                        "decision": decision.model_dump() if decision else None,
                        "query_spec": state.query_spec,
                        "lookup_spec": state.lookup_spec,
                        "group_spec": state.group_spec,
                        "temporal_scope": state.temporal_scope,
                        "requirement_spec": state.requirement_spec,
                        "result_descriptor": state.result_descriptor,
                        "sufficiency_decision": state.sufficiency_decision,
                        "aggregated_result": state.aggregated_result,
                    },
                )
            except Exception:
                response_message = None

        if not response_message:
            response_message = self._minimal_fallback_message(state)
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
            if final.get("success"):
                self.last_query_context = self._last_query_context_from_state(state)
        return final

    @staticmethod
    def _last_query_context_from_state(state: SalesGraphState) -> dict[str, Any] | None:
        if isinstance(state.query_spec, dict) and state.query_spec.get("tool_name"):
            return {
                "tool_name": state.query_spec.get("tool_name"),
                "intent": state.query_spec.get("intent"),
                "response_mode": state.query_spec.get("response_mode"),
                "arguments": dict(state.query_spec.get("arguments") or {}),
            }

        decision = state.decision
        if decision is None or decision.tool_name is None:
            return None
        return {
            "tool_name": decision.tool_name.value,
            "intent": decision.intent.value if decision.intent else None,
            "response_mode": (
                decision.response_mode.value if decision.response_mode else None
            ),
            "arguments": dict(decision.arguments or {}),
        }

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
    def _available_sales_fields(planning_context: dict[str, Any]) -> set[str]:
        return {
            str(column.get("sales_field") or "").strip()
            for column in list(planning_context.get("available_columns") or [])
            if str(column.get("sales_field") or "").strip()
        }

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
        return build_execution_plan_from_semantic_frame(
            frame,
            execution_date_fields=EXECUTION_DATE_FIELDS,
            mentions_basis_or_metric_gap=SalesGraphRunner._mentions_basis_or_metric_gap,
            is_current_snapshot_summary_amount_metric_frame=(
                SalesGraphRunner._is_current_snapshot_summary_amount_metric_frame
            ),
        )

        intent = frame.get("intent")
        response_mode = frame.get("response_mode")
        filters = dict(frame.get("filters") or {})
        temporal_scope = dict(frame.get("temporal_scope") or {})
        date_basis_resolution = dict(frame.get("date_basis_resolution") or {})
        capability_review = dict(frame.get("capability_review") or {})

        arguments = {
            **filters,
            **temporal_scope,
        }
        date_basis = frame.get("date_basis")
        if date_basis not in (None, "", []):
            arguments["date_basis"] = date_basis

        for key in ("requested_fields", "aggregation", "metric", "top", "sort_field", "sort_direction"):
            value = frame.get(key)
            if value not in (None, "", []):
                arguments[key] = value

        resolved_date_field = date_basis_resolution.get("resolved_date_field")
        if resolved_date_field not in (None, "", []):
            arguments["date_field"] = resolved_date_field
        elif date_basis not in (None, "", []) and date_basis in EXECUTION_DATE_FIELDS:
            arguments["date_field"] = date_basis
        else:
            arguments.pop("date_field", None)

        if date_basis_resolution.get("resolution_mode") == "tool_route":
            arguments.pop("date_field", None)

        confidence = max(float(frame.get("confidence") or 0.0), 0.8)
        capability_status = capability_review.get("status")
        has_complete_snapshot_metric = (
            SalesGraphRunner._is_current_snapshot_summary_amount_metric_frame(frame)
        )
        if capability_status == "needs_clarification":
            if has_complete_snapshot_metric and SalesGraphRunner._mentions_basis_or_metric_gap(
                list(capability_review.get("missing_information") or [])
                + [capability_review.get("reason")]
            ):
                capability_status = "single"
            else:
                return SalesExecutionPlan(
                    status=SalesPlanStatus.NEEDS_CLARIFICATION,
                    tool_name=SalesToolName.QUERY,
                    intent=SalesExecutionIntent.PROJECT_LIST,
                    response_mode=SalesResponseMode.LIST,
                    arguments=arguments,
                    confidence=max(float(capability_review.get("confidence") or confidence), 0.0),
                    reason=str(
                        capability_review.get("reason")
                        or frame.get("reason")
                        or "Additional information is required."
                    ),
                    missing_information=list(capability_review.get("missing_information") or []),
                    clarification_question=capability_review.get("clarification_question")
                    or frame.get("clarification_question")
                    or "추가 정보가 필요합니다.",
                    allow_free_text=True,
                )

        if False:
            return SalesExecutionPlan(
                status=SalesPlanStatus.NEEDS_CLARIFICATION,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments=arguments,
                confidence=max(float(capability_review.get("confidence") or confidence), 0.0),
                reason=str(
                    capability_review.get("reason")
                    or frame.get("reason")
                    or "Additional information is required."
                ),
                missing_information=list(capability_review.get("missing_information") or []),
                clarification_question=capability_review.get("clarification_question")
                or frame.get("clarification_question")
                or "추가 정보가 필요합니다.",
                allow_free_text=True,
            )

        if capability_status == "unsupported":
            return SalesExecutionPlan(
                status=SalesPlanStatus.UNSUPPORTED,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments=arguments,
                confidence=max(float(capability_review.get("confidence") or confidence), 0.0),
                reason=str(
                    capability_review.get("reason")
                    or frame.get("reason")
                    or "This sales request is not supported by the current capabilities."
                ),
            )
        reason = frame.get("reason") or "Semantic planner 결과를 실행 계획으로 매핑했습니다."

        if capability_review.get("strategy") == "summary_payload_compose":
            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments=arguments,
                confidence=max(float(capability_review.get("confidence") or confidence), confidence),
                reason=str(capability_review.get("reason") or reason),
                continue_previous_scope=bool(frame.get("continue_previous_scope")),
            )

        if (
            intent in (None, "", "unknown", "clarification")
            and SalesGraphRunner._has_executable_amount_summary(arguments)
            and not date_basis_resolution.get("needs_user_input")
        ):
            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.SUMMARY,
                intent=SalesExecutionIntent.SUMMARY,
                response_mode=SalesResponseMode.SUMMARY,
                arguments=arguments,
                confidence=confidence,
                reason=(
                    frame.get("reason")
                    or "Amount aggregation slots are complete, so the request can be executed as a summary."
                ),
                continue_previous_scope=bool(frame.get("continue_previous_scope")),
            )

        recovered_snapshot_metric = False
        if (
            (intent == "clarification" or frame.get("ambiguities"))
            and has_complete_snapshot_metric
            and SalesGraphRunner._mentions_basis_or_metric_gap(
                list(frame.get("ambiguities") or [])
                + [frame.get("clarification_question"), frame.get("critique_reason")]
            )
        ):
            intent = "summary"
            response_mode = "summary"
            recovered_snapshot_metric = True

        if intent == "clarification" or (frame.get("ambiguities") and not recovered_snapshot_metric):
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
            preferred_tool = date_basis_resolution.get("preferred_tool")
            if preferred_tool == SalesToolName.COLLECTION_DUE.value:
                return SalesExecutionPlan(
                    status=SalesPlanStatus.READY,
                    tool_name=SalesToolName.COLLECTION_DUE,
                    intent=SalesExecutionIntent.PROJECT_LIST,
                    response_mode=SalesResponseMode.LIST,
                    arguments=arguments,
                    confidence=confidence,
                    reason=reason,
                    continue_previous_scope=bool(frame.get("continue_previous_scope")),
                )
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

    @staticmethod
    def _has_executable_amount_summary(arguments: dict[str, Any]) -> bool:
        return has_executable_amount_summary(arguments)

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

    @staticmethod
    def _sanitize_tool_arguments(
        tool_name: SalesToolName | None,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(arguments, dict):
            return {}

        allowed_by_tool = {
            SalesToolName.QUERY: {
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
                "sort_field",
                "sort_direction",
                "requested_fields",
                "baseline_fields",
                "recommended_fields",
                "display_fields",
                "highlight_fields",
                "top",
            },
            SalesToolName.SUMMARY: {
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
                "period_label",
                "within_days",
                "business_amount_min",
                "business_amount_max",
                "metric",
                "aggregation",
                "requested_fields",
                "display_fields",
            },
            SalesToolName.GROUP_SUMMARY: {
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
                "period_label",
                "within_days",
                "business_amount_min",
                "business_amount_max",
                "metric",
                "aggregation",
                "group_by",
                "group_date_field",
                "requested_fields",
                "display_fields",
            },
            SalesToolName.PROJECT_LOOKUP: {
                "project_name",
                "project_id",
                "requested_fields",
                "candidate_limit",
            },
        }
        allowed = allowed_by_tool.get(tool_name)
        if not allowed:
            return {
                key: value
                for key, value in arguments.items()
                if value not in (None, "", [])
            }
        return {
            key: value
            for key, value in arguments.items()
            if key in allowed and value not in (None, "", [])
        }

    @staticmethod
    def _build_project_list_display_fields(
        *,
        baseline_fields: list[str],
        highlight_fields: list[str],
        recommended_fields: list[str],
    ) -> list[str]:
        fields = []
        fields.extend(baseline_fields)
        fields.extend(highlight_fields)
        fields.extend(recommended_fields)
        return list(dict.fromkeys(normalize_requested_fields(fields)))

    @staticmethod
    def _build_project_list_field_selection_reasons(
        *,
        arguments: dict[str, Any],
        baseline_fields: list[str],
        highlight_fields: list[str],
        recommended_fields: list[str],
        display_fields: list[str],
    ) -> dict[str, Any]:
        reasons: dict[str, Any] = {}
        for field in baseline_fields:
            reasons[field] = {
                "source": "baseline_fields",
                "reason": "Default project-list identity field.",
            }
        for field in highlight_fields:
            if field == arguments.get("sort_field"):
                reasons[field] = {
                    "source": "sort_field",
                    "reason": "Included because the project list is sorted by this field.",
                }
            elif field == arguments.get("date_field"):
                reasons[field] = {
                    "source": "date_field",
                    "reason": "Included because this is the active date filter basis.",
                }
            elif field in set(arguments.get("requested_fields") or []):
                reasons[field] = {
                    "source": "requested_fields",
                    "reason": "Included because the user explicitly requested this field.",
                }
            else:
                reasons.setdefault(
                    field,
                    {
                        "source": "highlight_fields",
                        "reason": "Included as a relevant highlight for the active filters.",
                    },
                )
        for field in recommended_fields:
            reasons.setdefault(
                field,
                {
                    "source": "recommended_fields",
                    "reason": "Included as a related context field for the request.",
                },
            )
        return {
            field: reasons[field]
            for field in display_fields
            if field in reasons
        }

    @staticmethod
    def _build_project_list_baseline_fields(
        *,
        arguments: dict[str, Any],
    ) -> list[str]:
        baseline_fields = list(BASELINE_PROJECT_FIELDS)
        if arguments.get("department") not in (None, "", []):
            baseline_fields.append("department")
        return list(dict.fromkeys(normalize_requested_fields(baseline_fields)))

    @staticmethod
    def _build_project_list_highlight_fields(
        *,
        arguments: dict[str, Any],
    ) -> list[str]:
        explicit = normalize_requested_fields(
            list(arguments.get("requested_fields") or [])
        )
        highlight_fields: list[str] = []

        for field in explicit:
            if field in {"project_name", "customer_name"}:
                continue
            highlight_fields.append(field)

        sort_field = arguments.get("sort_field")
        if isinstance(sort_field, str) and sort_field:
            highlight_fields.append(sort_field)

        date_field = arguments.get("date_field")
        if isinstance(date_field, str) and date_field:
            highlight_fields.append(date_field)
        elif arguments.get("contract_status") not in (None, "", []):
            highlight_fields.append("contract_date")

        if arguments.get("installment_type") in {"advance", "interim", "balance"}:
            installment_type = str(arguments.get("installment_type"))
            highlight_fields.extend(
                [
                    f"{installment_type}_due_date",
                    f"{installment_type}_collected_date",
                    f"{installment_type}_amount",
                ]
            )
        elif arguments.get("collection_status") not in (None, "", []):
            highlight_fields.append("collection_status")
        elif arguments.get("contract_status") not in (None, "", []):
            highlight_fields.append("contract_status")

        return list(dict.fromkeys(normalize_requested_fields(highlight_fields)))

    @staticmethod
    def _build_project_list_recommended_fields(
        *,
        arguments: dict[str, Any],
        baseline_fields: list[str],
        highlight_fields: list[str],
    ) -> list[str]:
        explicit = normalize_requested_fields(list(arguments.get("display_fields") or []))
        if explicit:
            return [
                field
                for field in explicit
                if field not in set(baseline_fields) and field not in set(highlight_fields)
            ]

        active_families: list[str] = []
        requested_fields = normalize_requested_fields(
            list(arguments.get("requested_fields") or [])
        )
        date_field = arguments.get("date_field")
        metric = arguments.get("metric")
        installment_type = arguments.get("installment_type")

        if any(field in EXECUTION_DATE_FIELDS for field in requested_fields) or (
            isinstance(date_field, str) and date_field in EXECUTION_DATE_FIELDS
        ):
            active_families.append("date")

        if any(field in AMOUNT_RELATED_DISPLAY_FIELDS for field in requested_fields) or metric in {
            "business_amount",
            "expected_collection_amount",
        }:
            active_families.append("amount")

        if installment_type in {"advance", "interim", "balance"} or metric == "expected_collection_amount":
            active_families.append("collection")
        elif arguments.get("collection_status") not in (None, "", []):
            active_families.extend(["collection", "status"])

        if any(
            arguments.get(key) not in (None, "", [])
            for key in ("contract_status", "collection_status", "inspection_status", "sales_stage")
        ):
            active_families.append("status")

        recommended_fields: list[str] = []
        for family in active_families:
            recommended_fields.extend(PROJECT_FIELD_FAMILIES.get(family, []))

        if installment_type in {"advance", "interim", "balance"}:
            recommended_fields.extend(
                [
                    f"{installment_type}_due_date",
                    f"{installment_type}_amount",
                ]
            )

        hidden_fields = set(baseline_fields) | set(highlight_fields)
        return [
            field
            for field in list(dict.fromkeys(normalize_requested_fields(recommended_fields)))
            if field not in hidden_fields
        ]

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
                "date_basis_resolution_mode": (
                    dict(state.date_basis_resolution or {}).get("resolution_mode")
                ),
                "date_basis_preferred_tool": (
                    dict(state.date_basis_resolution or {}).get("preferred_tool")
                ),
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
        expected_slot = expected_slot or SalesGraphRunner._infer_expected_slot(
            decision.missing_information
        )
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
    def _infer_expected_slot(missing_information: list[str] | None) -> str | None:
        for item in list(missing_information or []):
            normalized = str(item or "").strip().casefold()
            if normalized in SLOT_DEFINITIONS:
                return normalized
            if any(token in normalized for token in ("temporal", "date range", "date basis", "period")):
                return "temporal"
            if any(token in normalized for token in ("list_scope", "scope")):
                return "list_scope"
            if "collection" in normalized and "timing" in normalized:
                return "collection_timing"
        return None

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
    def _tool_name_from_value(tool_name: str | None) -> SalesToolName | None:
        if not tool_name:
            return None
        try:
            return SalesToolName(tool_name)
        except ValueError:
            return None

    @staticmethod
    def _intent_for_tool(tool_name: SalesToolName) -> SalesExecutionIntent:
        if tool_name == SalesToolName.PROJECT_LOOKUP:
            return SalesExecutionIntent.PROJECT_LOOKUP
        if tool_name == SalesToolName.GROUP_SUMMARY:
            return SalesExecutionIntent.GROUP_SUMMARY
        if tool_name == SalesToolName.RECOMMENDATIONS:
            return SalesExecutionIntent.RECOMMENDATION
        if tool_name == SalesToolName.SUMMARY:
            return SalesExecutionIntent.SUMMARY
        return SalesExecutionIntent.PROJECT_LIST

    @staticmethod
    def _response_mode_for_tool(tool_name: SalesToolName) -> SalesResponseMode:
        if tool_name == SalesToolName.PROJECT_LOOKUP:
            return SalesResponseMode.DETAIL
        if tool_name == SalesToolName.GROUP_SUMMARY:
            return SalesResponseMode.GROUP_SUMMARY
        if tool_name == SalesToolName.RECOMMENDATIONS:
            return SalesResponseMode.RECOMMENDATION
        if tool_name == SalesToolName.SUMMARY:
            return SalesResponseMode.SUMMARY
        return SalesResponseMode.LIST

    def _apply_sufficiency_retrieval_plan(
        self,
        state: SalesGraphState,
        sufficiency: dict[str, Any],
    ) -> bool:
        decision = state.decision
        if decision is None:
            return False

        target_tool = self._tool_name_from_value(
            str(sufficiency.get("recommended_tool") or "")
        )
        if target_tool is None:
            return False

        current_tool = decision.tool_name
        current_response_mode = decision.response_mode
        target_response_mode = self._response_mode_for_tool(target_tool)
        if current_tool == target_tool and current_response_mode == target_response_mode:
            return False

        decision.tool_name = target_tool
        decision.intent = self._intent_for_tool(target_tool)
        decision.response_mode = target_response_mode
        decision.reason = str(
            sufficiency.get("reason")
            or decision.reason
            or "Additional retrieval is required to satisfy the requested answer shape."
        )
        state.decision = decision
        state.selected_tools = []
        state.execution_mode = None
        state.lookup_spec = {}
        state.query_spec = {}
        state.group_spec = {}
        state.raw_result = None
        state.aggregated_result = None
        state.result_descriptor = {}
        state.sufficiency_retrieval_attempts += 1
        return True

    async def _apply_sufficiency_hitl(
        self,
        state: SalesGraphState,
        sufficiency: dict[str, Any],
    ) -> None:
        decision = state.decision
        if decision is None:
            return

        current_arguments = dict(decision.arguments or {})
        missing_information = list(sufficiency.get("missing_information") or [])
        clarification_question = str(
            sufficiency.get("clarification_question") or ""
        ).strip()

        if not clarification_question and self.clarification_builder is not None:
            clarification_plan = await self.clarification_builder.build(
                user_message=state.user_message,
                planning_context=state.planning_context,
                ambiguities=[],
                current_arguments=current_arguments,
                missing_information=missing_information,
            )
            clarification_question = clarification_plan.clarification_question

        if not clarification_question:
            clarification_question = "추가로 어떤 기준이 필요한지 알려주시면 더 정확히 조회할 수 있습니다."

        decision.status = SalesPlanStatus.NEEDS_CLARIFICATION
        decision.reason = str(
            sufficiency.get("reason")
            or decision.reason
            or "More information is required to complete this request."
        )
        decision.missing_information = missing_information
        decision.clarification_question = clarification_question
        decision.clarification_options = []
        decision.allow_free_text = True
        state.decision = decision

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
        payload["message"] = response_message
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
            payload_type = payload.get("type")
            if payload_type == "sales_project_list":
                lead = "사업 목록을 정리했습니다."
            elif payload_type == "sales_group_summary":
                lead = "그룹별 집계 결과를 정리했습니다."
            elif payload_type == "sales_summary":
                lead = "집계 결과를 정리했습니다."
            else:
                lead = "조회 결과를 정리했습니다."
        payload["message"] = str(lead).strip()
        return structured

    def _minimal_fallback_message(self, state: SalesGraphState) -> str | None:
        payload_type = self._payload_type(state.aggregated_result)
        payload = (
            state.aggregated_result.get("payload")
            if isinstance(state.aggregated_result, dict)
            else None
        )
        data = payload.get("data") if isinstance(payload, dict) else {}
        composite_result = data.get("composite_result") if isinstance(data, dict) else None

        if isinstance(composite_result, dict):
            components = list(composite_result.get("components") or [])
            labels = [str(item.get("label") or item.get("metric_id")) for item in components]
            operator = str(composite_result.get("operator") or "")
            value = composite_result.get("value")
            if labels and value not in (None, ""):
                if operator == "sum":
                    return f"{', '.join(labels)} 합산 결과는 {float(value):,.0f}입니다."
                if operator == "difference":
                    return f"{labels[0]}에서 {labels[1]}을 뺀 결과는 {float(value):,.0f}입니다."
                if operator == "ratio":
                    return f"{labels[0]} 대비 {labels[1]} 비율은 {float(value):.2f}입니다."
                if operator == "compare":
                    return f"{labels[0]}와 {labels[1]}의 차이는 {float(value):,.0f}입니다."

        if payload_type == "clarification_required":
            return None
        if payload_type == "sales_project_list":
            return "사업 목록을 정리했습니다."
        if payload_type == "sales_group_summary":
            return "그룹별 집계 결과를 정리했습니다."
        if payload_type == "sales_summary":
            return "집계 결과를 정리했습니다."
        if payload_type in {"sales_project_detail", "text"}:
            return None

        decision = state.decision
        if decision is None or decision.response_mode == SalesResponseMode.DETAIL:
            return None
        if decision.response_mode == SalesResponseMode.LIST:
            return "사업 목록을 정리했습니다."
        if decision.response_mode == SalesResponseMode.GROUP_SUMMARY:
            return "그룹별 집계 결과를 정리했습니다."
        if decision.response_mode == SalesResponseMode.SUMMARY:
            return "집계 결과를 정리했습니다."
        if decision.response_mode == SalesResponseMode.RECOMMENDATION:
            return "추천 항목을 정리했습니다."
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
