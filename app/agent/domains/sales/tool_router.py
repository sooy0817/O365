import json
import re
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator

from app.agent.contracts import ClarificationOption
from app.observability.langfuse_tracing import get_langchain_config


class SalesToolName(str, Enum):
    SUMMARY = "get_sales_summary"
    PROJECTS_BY_STAGE = "get_projects_by_stage"
    BID_DUE = "get_bid_due_projects"
    PROPOSAL_DUE = "get_proposal_due_projects"
    CONTRACT_DUE = "get_contract_due_projects"
    CONTRACT_AMOUNT_SUMMARY = "get_contract_amount_summary"
    COLLECTION_DUE = "get_collection_due_projects"
    OVERDUE_COLLECTION = "get_overdue_collection_projects"
    UNPAID_ADVANCE = "get_unpaid_advance_projects"
    UNPAID_BALANCE = "get_unpaid_balance_projects"
    EXPECTED_REVENUE = "get_expected_revenue"
    REVENUE_BY_MANAGER = "get_revenue_by_manager"
    REVENUE_BY_DEPARTMENT = "get_revenue_by_department"
    PROJECT_END_DUE = "get_project_end_due_projects"
    PROJECT_DETAIL = "get_sales_project_detail"
    GROUP_SUMMARY = "get_sales_group_summary"
    QUERY = "query_sales_projects"
    SEARCH = "search_sales_projects"
    FILTER = "filter_sales_projects"
    RECOMMENDATIONS = "get_sales_recommendations"
    AUTO = "auto"


class SalesPlanStatus(str, Enum):
    READY = "READY"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    UNSUPPORTED = "UNSUPPORTED"


class SalesExecutionIntent(str, Enum):
    SUMMARY = "summary"
    PROJECT_LIST = "project_list"
    PROJECT_DETAIL = "project_detail"
    RECOMMENDATION = "recommendation"
    GROUP_SUMMARY = "group_summary"


class SalesResponseMode(str, Enum):
    SUMMARY = "summary"
    LIST = "list"
    DETAIL = "detail"
    RECOMMENDATION = "recommendation"
    GROUP_SUMMARY = "group_summary"


class SalesExecutionPlan(BaseModel):
    status: SalesPlanStatus = SalesPlanStatus.READY
    tool_name: SalesToolName | None = None
    intent: SalesExecutionIntent | None = None
    response_mode: SalesResponseMode | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)
    response_lead: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    clarification_options: list[ClarificationOption] = Field(default_factory=list)
    allow_free_text: bool = True

    @model_validator(mode="after")
    def validate_plan(self):
        if self.status == SalesPlanStatus.READY:
            if self.tool_name is None:
                raise ValueError("Ready plan requires a target tool")
            if self.intent is None or self.response_mode is None:
                raise ValueError("Ready plan requires intent and response_mode")
        if self.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            if self.tool_name is None:
                raise ValueError("Clarification requires a target tool")
            if not self.clarification_question:
                raise ValueError("Clarification requires a question")
            if len(self.clarification_options) < 2:
                raise ValueError("Clarification requires at least two options")
        return self


class SalesAmbiguityReview(BaseModel):
    needs_clarification: bool
    reason: str = Field(min_length=1)
    question: str | None = None
    options: list[ClarificationOption] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)


class SalesClarificationDraft(BaseModel):
    question: str = Field(min_length=1)
    options: list[ClarificationOption] = Field(min_length=2, max_length=5)


def build_sales_tool_router_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
너는 영업 질문을 실행 계획으로 바꾸는 Sales Query Planner다.

실행 환경:
{context_json}

반환 규칙:
1. 사용자의 질문을 intent, response_mode, arguments로 구조화한다.
2. 일반 목록과 여러 AND 조건 조합은 query_sales_projects를 우선 사용한다.
3. 전체 현황은 get_sales_summary를 사용하고, 전용 계산이 있는 경우 해당 집계 tool을 사용한다.
4. 특정 사업 상세는 get_sales_project_detail을 사용한다.
5. 추천/후속조치는 get_sales_recommendations를 사용한다.
6. 정보가 부족하면 NEEDS_CLARIFICATION을 반환한다.
7. 실제로 처리 불가능하면 UNSUPPORTED를 반환한다.

tool 선택 기준:
- 전체 현황, 상태별 현황, 담당자/부서 조건을 포함한 종합 요약 -> get_sales_summary
- 사업 목록, 일정 목록, 상태 필터 목록, 키워드 검색, 키워드+필터 조합 -> query_sales_projects
- 부서별/담당자별/상태별/날짜별로 묶어서 보여주는 요약은 get_sales_group_summary
- 입찰/제안/계약/수금/종료 일정, 미수금, 담당자·부서별 매출처럼 실행 환경에 정확한 전용 tool이 있으면 해당 tool을 선택할 수 있다.
- 특정 project_id 또는 한 사업 상세 -> get_sales_project_detail
- 추천, follow-up 후보, 임박/연체 조치 제안 -> get_sales_recommendations

response_mode 규칙:
- 숫자/집계 중심이면 summary
- 사업 목록이면 list
- 한 사업 상세면 detail
- 추천 결과면 recommendation
- 부서별/담당자별/날짜별로 묶는 요약이면 group_summary

arguments 규칙:
- query_sales_projects에는 keyword, sales_stage, contract_status, collection_status,
  inspection_status, owner_name, department, priority, date_field, date_from, date_to,
  period, within_days, business_amount_min, business_amount_max, group_by, group_date_field, top
  중 필요한 값만 넣는다.
- get_sales_summary에는 sales_stage, contract_status, collection_status,
  inspection_status, owner_name, department, priority, date_field, date_from, date_to,
  period, within_days, business_amount_min, business_amount_max 중 필요한 값만 넣는다.
- get_sales_group_summary에는 sales_stage, contract_status, collection_status,
  inspection_status, owner_name, department, priority, date_field, date_from, date_to,
  period, within_days, business_amount_min, business_amount_max, group_by, group_date_field 중
  필요한 값만 넣는다.
- get_sales_project_detail에는 project_id만 넣는다.
- 같은 요청에서 period와 date_from/date_to와 within_days를 불필요하게 중복 지정하지 않는다.

모호성 판단:
- "진행중", "완료", "예정", "연체", "보류", "실패" 같은 상태 표현이
  사업 단계 / 계약 상태 / 수금 상태 / 검수 상태 중 어느 필드인지 불명확하면 clarification이다.
- "마감 일정"이 입찰, 제안서 제출, 계약 예정, 프로젝트 종료 중 무엇인지 불명확하면 clarification이다.
- "매출"이 사업금액인지 예상 수금액인지 불명확하면 clarification이다.
- "전체 현황"을 요청했는데 사용자가 특정 상태만 보고 싶은지 전체 사업을 보는지 모호하면 clarification 가능하다.
- clarification 옵션에는 필요하면 "전체 사업 보기"도 포함할 수 있다.

title이나 최종 카드 문구는 만들지 말고 response_lead만 짧게 제안한다.
결과 건수나 금액은 추측하지 않는다.

반드시 SalesExecutionPlan 구조만 반환한다.
""".strip()


class SalesToolRouter:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(
            SalesExecutionPlan,
            method="function_calling",
        )
        self.ambiguity_reviewer = llm.with_structured_output(
            SalesAmbiguityReview,
            method="function_calling",
        )
        self.clarification_writer = llm.with_structured_output(
            SalesClarificationDraft,
            method="function_calling",
        )

    @staticmethod
    def _ambiguity_hint(user_message: str) -> str | None:
        normalized = "".join(user_message.split()).casefold()
        rules = (
            (
                "마감",
                ("입찰", "제안", "계약", "종료", "수금", "선금", "잔금"),
                "어떤 종류의 마감 일정인지 확인이 필요합니다.",
            ),
            (
                "매출",
                ("사업금액", "예상수금", "수금", "계약예정금액"),
                "어떤 금액 기준으로 볼지 확인이 필요합니다.",
            ),
        )
        for keyword, qualifiers, hint in rules:
            if keyword in normalized and not any(value in normalized for value in qualifiers):
                return hint
        return None

    @staticmethod
    def _status_scope_hint(user_message: str) -> str | None:
        normalized = "".join(user_message.split()).casefold()
        ambiguous_status_words = ("진행중", "완료", "예정", "연체", "보류", "실패")
        field_keywords = ("사업단계", "단계", "계약상태", "계약", "수금상태", "수금", "검수상태", "검수")
        if any(word in normalized for word in ambiguous_status_words) and not any(
            word in normalized for word in field_keywords
        ):
            return "상태 표현이 어느 필드 기준인지 확인이 필요합니다."
        return None

    async def _review_ambiguity(
        self,
        user_message: str,
        decision: SalesExecutionPlan,
        planning_context: dict[str, Any],
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY or decision.tool_name == SalesToolName.AUTO:
            return decision

        if self._has_explicit_date_scope(user_message):
            return decision

        tools = [
            {
                "name": schema.get("name"),
                "description": schema.get("description"),
            }
            for schema in planning_context.get("tool_schemas", [])
        ]
        ambiguity_hint = self._status_scope_hint(user_message) or self._ambiguity_hint(user_message)
        if ambiguity_hint:
            draft = await self.clarification_writer.ainvoke(
                [
                    (
                        "system",
                        """너는 영업 질문용 추가 질문 작성기다.
모호성을 해소할 수 있도록 자연스러운 질문 하나와 서로 겹치지 않는 선택지 2~5개를 만든다.
상태가 모호하면 사업 단계 / 계약 상태 / 수금 상태 / 검수 상태처럼 필드 기준으로 묻는다.
필요하면 전체 사업 보기도 선택지로 넣는다.
arguments_patch에는 query_sales_projects 또는 get_sales_summary에 바로 합칠 수 있는 인자만 넣는다.""",
                    ),
                    (
                        "user",
                        json.dumps(
                            {
                                "user_message": user_message,
                                "ambiguity": ambiguity_hint,
                                "available_tools": tools,
                                "selected_tool": decision.tool_name.value if decision.tool_name else None,
                                "base_arguments": decision.arguments,
                            },
                            ensure_ascii=False,
                        ),
                    ),
                ],
                config=get_langchain_config(
                    tags=["sales-clarification-writer"],
                    metadata={"component": "sales-clarification-writer"},
                ),
            )
            if not isinstance(draft, SalesClarificationDraft):
                draft = SalesClarificationDraft.model_validate(draft)
            decision.status = SalesPlanStatus.NEEDS_CLARIFICATION
            decision.clarification_question = draft.question
            decision.clarification_options = draft.options
            decision.missing_information = [ambiguity_hint]
            decision.reason = ambiguity_hint
            return decision

        review = await self.ambiguity_reviewer.ainvoke(
            [
                (
                    "system",
                    """너는 Sales Query Planner의 모호성 검토자다.
사용자 질문에 서로 다른 필드 해석이나 계산 기준이 둘 이상 실제로 가능하면 needs_clarification=true다.
clarification이 필요하면 질문과 2개 이상의 선택지를 만든다.
반드시 SalesAmbiguityReview 구조만 반환한다.""",
                ),
                (
                    "user",
                    json.dumps(
                        {
                            "user_message": user_message,
                            "selected_decision": decision.model_dump(mode="json"),
                            "available_tools": tools,
                        },
                        ensure_ascii=False,
                    ),
                ),
            ],
            config=get_langchain_config(
                tags=["sales-ambiguity-review"],
                metadata={"component": "sales-ambiguity-review"},
            ),
        )
        if not isinstance(review, SalesAmbiguityReview):
            review = SalesAmbiguityReview.model_validate(review)
        if not review.needs_clarification or not review.question or len(review.options) < 2:
            return decision
        decision.status = SalesPlanStatus.NEEDS_CLARIFICATION
        decision.clarification_question = review.question
        decision.clarification_options = review.options
        decision.missing_information = review.missing_information
        decision.reason = review.reason
        return decision

    @staticmethod
    def _has_explicit_date_scope(user_message: str) -> bool:
        normalized = "".join(user_message.split()).casefold()
        date_fields = (
            "입찰",
            "제안",
            "계약",
            "착수",
            "종료",
            "선금",
            "중도금",
            "잔금",
            "수금",
        )
        range_patterns = (
            r"\d+일(?:이내|내|안)",
            r"(?:이번|다음|금|차)주",
            r"(?:이번|다음|금|차)달",
            r"\d{1,2}월",
            r"\d{4}[-./]\d{1,2}[-./]\d{1,2}",
            r"오늘|내일|모레",
        )
        return any(field in normalized for field in date_fields) and any(
            re.search(pattern, normalized) for pattern in range_patterns
        )

    @staticmethod
    def _month_range(year: int, month: int) -> tuple[str, str]:
        start = date(year, month, 1)
        if month == 12:
            end = date(year + 1, 1, 1) - timedelta(days=1)
        else:
            end = date(year, month + 1, 1) - timedelta(days=1)
        return start.isoformat(), end.isoformat()

    def _normalize_explicit_month(
        self,
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY:
            return decision

        match = re.search(r"(?:(\d{4})년\s*)?(\d{1,2})월", user_message)
        if match is None:
            return decision

        month = int(match.group(2))
        if month < 1 or month > 12:
            return decision

        if match.group(1):
            year = int(match.group(1))
        else:
            current = datetime.now(ZoneInfo("Asia/Seoul"))
            year = current.year if month >= current.month else current.year + 1

        start, end = self._month_range(year, month)
        arguments = dict(decision.arguments)
        arguments.pop("period", None)
        arguments.pop("within_days", None)

        if decision.tool_name in {
            SalesToolName.QUERY,
            SalesToolName.GROUP_SUMMARY,
            SalesToolName.FILTER,
        }:
            if "date_field" not in arguments:
                date_field = self._infer_date_field(user_message)
                if date_field:
                    arguments["date_field"] = date_field
            arguments["date_from"] = start
            arguments["date_to"] = end
            decision.arguments = arguments
            return decision

        if decision.tool_name == SalesToolName.SUMMARY:
            decision.arguments = arguments
        return decision

    @staticmethod
    def _infer_group_by(user_message: str) -> tuple[str | None, str | None]:
        normalized = "".join(user_message.split())
        rules = (
            (("부서별", "부서"), ("department", None)),
            (("담당자별", "담당자"), ("owner_name", None)),
            (("사업단계별", "단계별", "사업별"), ("sales_stage", None)),
            (("계약상태별", "계약상태"), ("contract_status", None)),
            (("수금상태별", "수금상태"), ("collection_status", None)),
            (("검수상태별", "검수상태"), ("inspection_status", None)),
            (("우선순위별", "우선순위"), ("priority", None)),
            (("날짜별", "일자별"), ("date", None)),
        )
        for keywords, group in rules:
            if any(keyword in normalized for keyword in keywords):
                return group
        return None, None

    def _normalize_group_summary(
        self,
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY:
            return decision

        arguments = dict(decision.arguments)
        group_by = arguments.get("group_by")
        group_date_field = arguments.get("group_date_field")

        if not group_by:
            inferred_group_by, inferred_group_date_field = self._infer_group_by(user_message)
            if inferred_group_by:
                group_by = inferred_group_by
                arguments["group_by"] = inferred_group_by
            if inferred_group_date_field:
                group_date_field = inferred_group_date_field
                arguments["group_date_field"] = inferred_group_date_field

        if not group_by:
            return decision

        if group_by == "date" and not group_date_field:
            date_field = arguments.get("date_field") or self._infer_date_field(user_message)
            if date_field:
                arguments["group_date_field"] = date_field
                group_date_field = date_field

        decision.tool_name = SalesToolName.GROUP_SUMMARY
        decision.response_mode = SalesResponseMode.GROUP_SUMMARY
        if decision.intent is None:
            decision.intent = SalesExecutionIntent.GROUP_SUMMARY
        decision.arguments = arguments
        return decision

    @staticmethod
    def _infer_date_field(user_message: str) -> str | None:
        field_keywords = [
            ("입찰", "bid_due_date"),
            ("제안", "proposal_due_date"),
            ("계약", "contract_due_date"),
            ("착수", "start_due_date"),
            ("종료", "project_end_date"),
            ("선금", "advance_due_date"),
            ("중도금", "interim_due_date"),
            ("잔금", "balance_due_date"),
            ("수금", "balance_due_date"),
        ]
        for keyword, field in field_keywords:
            if keyword in user_message:
                return field
        return None

    async def route(
        self,
        user_message: str,
        planning_context: dict[str, Any],
    ) -> SalesExecutionPlan:
        result = await self.classifier.ainvoke(
            [
                ("system", build_sales_tool_router_prompt(planning_context)),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["sales-query-planner"],
                metadata={"component": "sales-query-planner"},
            ),
        )
        if not isinstance(result, SalesExecutionPlan):
            result = SalesExecutionPlan.model_validate(result)
        reviewed = await self._review_ambiguity(user_message, result, planning_context)
        reviewed = self._normalize_group_summary(user_message, reviewed)
        return self._normalize_explicit_month(user_message, reviewed)
