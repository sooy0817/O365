import asyncio
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.observability.langfuse_tracing import get_langchain_config


def is_rate_limit_error(exc: Exception) -> bool:
    if getattr(exc, "status_code", None) == 429:
        return True
    if getattr(exc, "code", None) in {"rate_limit_exceeded", "rate_limited"}:
        return True
    name = exc.__class__.__name__.casefold()
    text = str(exc).casefold()
    return "ratelimit" in name or "rate limit" in text or "rate_limit" in text


def _retry_delay_seconds(exc: Exception, attempt: int) -> float:
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is not None:
        try:
            return max(float(retry_after), 0.0)
        except (TypeError, ValueError):
            pass

    text = str(exc)
    match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*ms", text, re.IGNORECASE)
    if match:
        return max(float(match.group(1)) / 1000.0, 0.0)
    match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*s", text, re.IGNORECASE)
    if match:
        return max(float(match.group(1)), 0.0)

    return min(0.5 * (2 ** attempt), 4.0)


async def _ainvoke_with_rate_limit_retry(
    classifier: Any,
    messages: list[tuple[str, str]],
    *,
    config: dict[str, Any],
    max_attempts: int = 3,
) -> Any:
    for attempt in range(max_attempts):
        try:
            return await classifier.ainvoke(messages, config=config)
        except Exception as exc:
            if not is_rate_limit_error(exc) or attempt >= max_attempts - 1:
                raise
            await asyncio.sleep(_retry_delay_seconds(exc, attempt))

    raise RuntimeError("unreachable rate-limit retry state")


class SalesMeaningFrame(BaseModel):
    subject_frame: dict[str, Any] = Field(default_factory=dict)
    operation_frame: dict[str, Any] = Field(default_factory=dict)
    event_frame: dict[str, Any] = Field(default_factory=dict)
    ordering_frame: dict[str, Any] = Field(default_factory=dict)
    grouping_frame: dict[str, Any] = Field(default_factory=dict)
    aggregation_frame: dict[str, Any] = Field(default_factory=dict)
    ranking_frame: dict[str, Any] = Field(default_factory=dict)
    temporal_semantics: dict[str, Any] = Field(default_factory=dict)
    field_frame: dict[str, Any] = Field(default_factory=dict)
    interpretation: str | None = None
    ambiguities: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str

    @field_validator(
        "subject_frame",
        "operation_frame",
        "event_frame",
        "ordering_frame",
        "grouping_frame",
        "aggregation_frame",
        "ranking_frame",
        "temporal_semantics",
        "field_frame",
        mode="before",
    )
    @classmethod
    def normalize_dicts(cls, value):
        return value or {}


class SalesIntentPlan(BaseModel):
    response_shape: Literal[
        "project_list",
        "summary",
        "group_summary",
        "project_field",
        "recommendation",
        "clarification",
        "unknown",
    ]
    intent: Literal[
        "project_list",
        "summary",
        "group_summary",
        "project_field",
        "recommendation",
        "clarification",
        "unknown",
    ]
    response_mode: Literal[
        "list",
        "summary",
        "group_summary",
        "detail",
        "recommendation",
        "clarification",
    ]
    subject_frame: dict[str, Any] = Field(default_factory=dict)
    operation_frame: dict[str, Any] = Field(default_factory=dict)
    event_frame: dict[str, Any] = Field(default_factory=dict)
    ordering_frame: dict[str, Any] = Field(default_factory=dict)
    grouping_frame: dict[str, Any] = Field(default_factory=dict)
    aggregation_frame: dict[str, Any] = Field(default_factory=dict)
    ranking_frame: dict[str, Any] = Field(default_factory=dict)
    temporal_semantics: dict[str, Any] = Field(default_factory=dict)
    field_frame: dict[str, Any] = Field(default_factory=dict)
    interpretation: str | None = None
    ambiguities: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str

    @field_validator(
        "subject_frame",
        "operation_frame",
        "event_frame",
        "ordering_frame",
        "grouping_frame",
        "aggregation_frame",
        "ranking_frame",
        "temporal_semantics",
        "field_frame",
        mode="before",
    )
    @classmethod
    def normalize_dicts(cls, value):
        return value or {}


class SalesPlanCritique(BaseModel):
    decision: Literal["continue", "replan", "clarify"]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    missing_evidence: list[str] = Field(default_factory=list)
    relation_hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    needs_user_input: bool = False
    needs_retrieval_expansion: bool = False


def build_sales_intent_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)

    return f"""
You are the Sales Question Understanding node.

Execution context:
{context_json}

Return only SalesMeaningFrame. Do not return response_shape, intent,
response_mode, or tool_name.

Responsibilities:
- Extract meaning frames only.
- Do not decide whether the answer is project_list, group_summary, summary,
  project_field, recommendation, or clarification.
- Do not choose tools.

Meaning frames:
- interpretation: short business-language paraphrase.
- subject_frame: target entity and granularity. Example:
  {{"entity":"project","granularity":"row"}}.
- operation_frame: semantic operation only. Examples:
  {{"type":"list"}}, {{"type":"sort"}}, {{"type":"aggregate"}}, {{"type":"group"}}.
- event_frame: business event/state and date basis. Example:
  {{"event_type":"proposal_due","date_basis":"proposal_due_date"}}.
- temporal_semantics: time meaning. Example:
  {{"kind":"range","period":"next_week"}}.
- ordering_frame: row ordering only. Example:
  {{"field":"business_amount","direction":"desc"}}.
- grouping_frame: explicit grouping dimensions only. Example:
  {{"dimensions":["owner_name"]}}.
- aggregation_frame: explicit aggregate function/metric only. Example:
  {{"function":"sum","metric":"business_amount"}}.
- ranking_frame: compatibility ranking hints such as latest/top N. Example:
  {{"rank_type":"latest","date_basis":"contract_date","sort_direction":"desc","top":5}}.
- field_frame: single-project field lookup only. Example:
  {{"project_name_candidate":"A project","fields":["business_amount"]}}.

Important:
- A request with ordering_frame and no grouping_frame/aggregation_frame is a
  row-level meaning, but do not emit project_list here.
- Phrases like "organize" or "summarize" are not enough to create
  grouping_frame or aggregation_frame.
- "recent/latest + N rows" is ranking and limiting. It is not by itself a
  request for this month, last month, this year, or a start date.
- "as of today + latest/recent + N rows" should become an upper-bound concept,
  not a one-day range.
""".strip()



def build_sales_plan_critique_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
You are the Sales Planner Critic.

Execution context:
{context_json}

Your job:
- Critically evaluate whether the current planner interpretation is strong enough.
- Choose exactly one decision:
  - continue: current interpretation is sufficient to proceed
  - replan: internal reinterpretation could likely improve the answer
  - clarify: user input is genuinely required

Evaluate the evidence holistically:
- Does the planner intent match the user's actual request?
- Is the project reference interpretation strong enough?
- Is the temporal interpretation sufficient?
- Are the requested fields specific enough?
- Are there unresolved ambiguities?
- Can the issue be fixed by internal replanning, or does it truly require the user?

Important:
- Do not apply rigid hardcoded rules mechanically.
- Use relation_hypotheses to describe plausible relationship interpretations.
- Use missing_evidence to describe what is still insufficient.
- Choose clarify only when user input is truly required.
- Choose replan when internal reinterpretation or retrieval expansion is likely enough.
- If evidence.slot_frame.date_basis is already a concrete field such as contract_due_date,
  bid_due_date, proposal_due_date, or project_end_date, do not ask for date-basis clarification
  again unless the evidence is conflicting.
- If evidence.slot_frame.requested_fields already contains a concrete date field, usually treat
  that as sufficient date-basis evidence.
- If the user asks for plural results such as "?ъ뾽??, "紐⑸줉", or "紐⑤몢 蹂댁뿬以?, prefer
  a list-style hypothesis over a single-project detail hypothesis unless the evidence strongly
  points to one specific project.

Return only the SalesPlanCritique schema.
""".strip()


def _frame_has_value(frame: dict[str, Any], keys: tuple[str, ...]) -> bool:
    return any(frame.get(key) not in (None, "", []) for key in keys)


def canonicalize_sales_intent_plan(
    plan: SalesIntentPlan | SalesMeaningFrame | dict[str, Any],
) -> SalesIntentPlan:
    if isinstance(plan, SalesIntentPlan):
        data = plan.model_dump()
    elif isinstance(plan, SalesMeaningFrame):
        data = plan.model_dump()
    else:
        data = dict(plan or {})

    ordering_frame = dict(data.get("ordering_frame") or {})
    ranking_frame = dict(data.get("ranking_frame") or {})
    grouping_frame = dict(data.get("grouping_frame") or {})
    aggregation_frame = dict(data.get("aggregation_frame") or {})
    field_frame = dict(data.get("field_frame") or {})
    operation_frame = dict(data.get("operation_frame") or {})
    subject_frame = dict(data.get("subject_frame") or {})

    has_ordering = _frame_has_value(
        ordering_frame,
        ("field", "sort_field", "direction", "sort_direction", "top"),
    ) or _frame_has_value(
        ranking_frame,
        ("sort_field", "rank_field", "sort_direction", "top"),
    )
    has_grouping = _frame_has_value(
        grouping_frame,
        ("field", "fields", "dimension", "dimensions", "by"),
    )
    has_aggregation = _frame_has_value(
        aggregation_frame,
        ("function", "metric", "metrics", "measure"),
    )
    has_field_lookup_target = _frame_has_value(
        field_frame,
        ("project_name", "project_name_candidate"),
    )
    has_requested_fields = _frame_has_value(
        field_frame,
        ("fields", "requested_fields"),
    )
    has_field_lookup = has_field_lookup_target and has_requested_fields
    operation_type = str(operation_frame.get("type") or "").strip().casefold()
    granularity = str(subject_frame.get("granularity") or "").strip().casefold()

    data.setdefault("response_shape", "unknown")
    data.setdefault("intent", "unknown")
    data.setdefault("response_mode", "clarification")

    if has_field_lookup or (
        operation_type in {"field_lookup", "lookup_field", "detail"}
        and has_field_lookup_target
    ):
        data["response_shape"] = "project_field"
        data["intent"] = "project_field"
        data["response_mode"] = "detail"
    elif has_grouping:
        data["response_shape"] = "group_summary"
        data["intent"] = "group_summary"
        data["response_mode"] = "group_summary"
    elif has_aggregation:
        data["response_shape"] = "summary"
        data["intent"] = "summary"
        data["response_mode"] = "summary"
    elif has_ordering and not has_grouping and not has_aggregation:
        if not data.get("subject_frame"):
            data["subject_frame"] = {
                "entity": "project",
                "granularity": "row",
            }
        if not data.get("operation_frame"):
            data["operation_frame"] = {"type": "sort"}

        data["response_shape"] = "project_list"
        data["intent"] = "project_list"
        data["response_mode"] = "list"
    elif granularity in {"row", "record", "item", "project"} or operation_type in {"list", "filter"}:
        data["response_shape"] = "project_list"
        data["intent"] = "project_list"
        data["response_mode"] = "list"
    elif data.get("ambiguities"):
        data["response_shape"] = "clarification"
        data["intent"] = "clarification"
        data["response_mode"] = "clarification"

    return SalesIntentPlan.model_validate(data)


class SalesSemanticIntentPlanner:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(
            SalesMeaningFrame,
            method="function_calling",
        )

    async def plan(
        self,
        user_message: str,
        planning_context: dict[str, Any],
    ) -> SalesMeaningFrame:
        result = await _ainvoke_with_rate_limit_retry(
            self.classifier,
            [
                ("system", build_sales_intent_prompt(planning_context)),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["sales-intent-planner"],
                metadata={"component": "sales-intent-planner"},
            ),
        )

        if isinstance(result, SalesMeaningFrame):
            return result

        return SalesMeaningFrame.model_validate(result)


class SalesSemanticPlanCritic:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(
            SalesPlanCritique,
            method="function_calling",
        )

    async def critique(
        self,
        *,
        user_message: str,
        planning_context: dict[str, Any],
        evidence: dict[str, Any],
    ) -> SalesPlanCritique:
        result = await _ainvoke_with_rate_limit_retry(
            self.classifier,
            [
                ("system", build_sales_plan_critique_prompt(planning_context)),
                (
                    "user",
                    json.dumps(
                        {
                            "user_message": user_message,
                            "evidence": evidence,
                        },
                        ensure_ascii=False,
                        default=str,
                    ),
                ),
            ],
            config=get_langchain_config(
                tags=["sales-plan-critic"],
                metadata={"component": "sales-plan-critic"},
            ),
        )

        if isinstance(result, SalesPlanCritique):
            return result

        return SalesPlanCritique.model_validate(result)
