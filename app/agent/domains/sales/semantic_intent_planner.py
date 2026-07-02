import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.observability.langfuse_tracing import get_langchain_config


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
    event_frame: dict[str, Any] = Field(default_factory=dict)
    ranking_frame: dict[str, Any] = Field(default_factory=dict)
    temporal_semantics: dict[str, Any] = Field(default_factory=dict)
    interpretation: str | None = None
    ambiguities: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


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
당신은 영업 질문의 의도를 분류하는 Sales Intent Planner입니다.

실행 맥락:
{context_json}

반드시 SalesIntentPlan 구조로만 답하세요.
tool 이름은 고르지 마세요.

intent 값:
- project_list
- summary
- group_summary
- project_field
- recommendation
- clarification
- unknown

response_mode 값:
- list
- summary
- group_summary
- detail
- recommendation
- clarification

판단 규칙:
- 사용자가 원하는 반환 형태를 우선 판단합니다.
- 합계, 총액, 평균, 비율, 건수, 금액을 묻는 경우 summary일 가능성이 높습니다.
- 목록, 모두 보여줘, 어떤 사업들이 있는지처럼 복수 결과를 요구하면 project_list일 가능성이 높습니다.
- 담당자별, 부서별, 상태별, 날짜별처럼 기준별 집계를 요구하면 group_summary일 가능성이 높습니다.
- 특정 사업 하나의 금액, 일정, 담당자, 상태 같은 세부 정보를 물으면 project_field입니다.
- 추천, 우선순위, 위험한 사업 같은 판단 요청은 recommendation입니다.
- 실행에 필요한 필수 기준이 부족하면 clarification입니다.
- 모호하면 intent="clarification", response_mode="clarification"으로 둡니다.

예시:
사용자: 진행중이면서 1억 이상인 사업 보여줘
반환:
{{
  "response_shape": "project_list",
  "intent": "project_list",
  "response_mode": "list",
  "ambiguities": [],
  "confidence": 0.9,
  "reason": "조건에 맞는 사업 목록 조회 요청입니다."
}}

사용자: 담당자별 매출 보여줘
반환:
{{
  "response_shape": "group_summary",
  "intent": "group_summary",
  "response_mode": "group_summary",
  "ambiguities": [],
  "confidence": 0.9,
  "reason": "담당자 기준 집계 요청입니다."
}}

사용자: 이번 주 마감 사업 보여줘
반환:
{{
  "response_shape": "clarification",
  "intent": "clarification",
  "response_mode": "clarification",
  "ambiguities": ["어떤 날짜 기준의 마감인지 불명확합니다."],
  "confidence": 0.75,
  "reason": "기간은 있지만 날짜 기준이 불명확합니다."
}}
""".strip() + """

General boundary rules:
- Sorted or ranked project rows are project_list, not group_summary.
- group_summary requires an explicit grouping dimension such as owner,
  department, status, stage, date, customer, or an explicit grouped/aggregate
  request.
- Words like "정리해줘", "기준", "순", "상위", and "top" are not enough by themselves
  to infer group_summary.
Natural language understanding frame:
- Fill interpretation with a short business-language paraphrase of what the
  user wants before choosing any tool.
- Fill event_frame with the business event/state implied by the wording.
  Example: "contracted projects" means
  {"event_type":"contracted","status_filter":{"contract_status":"완료"},"date_basis":"contract_date"}.
- Fill ranking_frame for "recent/latest/top N" row requests.
  Example: "latest 5 contracted projects" means
  {"rank_type":"latest","date_basis":"contract_date","sort_direction":"desc","top":5}.
- Fill temporal_semantics with the meaning of time expressions.
  Use {"kind":"range"} for "today's contracts", "this month", and explicit
  date ranges. Use {"kind":"as_of","anchor":"today"} for "as of today/currently"
  when combined with latest/recent/ranked rows.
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
- If the user asks for plural results such as "사업들", "목록", or "모두 보여줘", prefer
  a list-style hypothesis over a single-project detail hypothesis unless the evidence strongly
  points to one specific project.

Return only the SalesPlanCritique schema.
""".strip()


class SalesSemanticIntentPlanner:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(
            SalesIntentPlan,
            method="function_calling",
        )

    async def plan(
        self,
        user_message: str,
        planning_context: dict[str, Any],
    ) -> SalesIntentPlan:
        result = await self.classifier.ainvoke(
            [
                ("system", build_sales_intent_prompt(planning_context)),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["sales-intent-planner"],
                metadata={"component": "sales-intent-planner"},
            ),
        )

        if isinstance(result, SalesIntentPlan):
            return result

        return SalesIntentPlan.model_validate(result)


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
        result = await self.classifier.ainvoke(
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
