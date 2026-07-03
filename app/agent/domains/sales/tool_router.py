import json
import re
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator

from app.agent.contracts import ClarificationOption
from app.observability.langfuse_tracing import get_langchain_config
from app.sales.sales_schema import (
    COLLECTION_STATUS_VALUES,
    CONTRACT_STATUS_VALUES,
    INSPECTION_STATUS_VALUES,
    SALES_STAGE_VALUES,
)

from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)

from app.agent.domains.sales.question_models import (
    SalesMetricSpec,
    SalesQuestionUnderstanding,
    SalesAmbiguityReview,
    SalesClarificationDraft,
)
from app.agent.domains.sales.intent_correction import (
    force_ranked_row_list_plan,
    has_grouping_signal,
)

STATUS_VALUE_FIELDS = {
    "sales_stage": SALES_STAGE_VALUES,
    "contract_status": CONTRACT_STATUS_VALUES,
    "collection_status": COLLECTION_STATUS_VALUES,
    "inspection_status": INSPECTION_STATUS_VALUES,
}


def build_sales_question_understanding_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
너는 영업 사용자의 자연어 질문을 실행 전 의미 구조로 분석하는 Sales Question Understanding 모듈이다.

실행 환경:
{context_json}

책임:
- 이 노드는 최종 intent, response mode, tool을 결정하지 않는다.
- 사용자의 자연어를 아래 meaning frame으로만 분해한다.
- 실제 사업명이 존재하는지는 판단하지 않는다. 사업명 검증은 이후 resolver가 수행한다.
- 목록/집계/요약 여부의 최종 결정은 semantic canonicalizer가 수행한다.

채워야 할 meaning frame:
- interpretation: 사용자가 원하는 것을 업무 언어로 짧게 풀어쓴다.
- subject_frame: 대상과 입도. 예: {"entity":"project","granularity":"row"}.
- operation_frame: 의미상 작업. 예: {"type":"list"}, {"type":"sort"}, {"type":"aggregate"}, {"type":"group"}.
- event_frame: 업무 이벤트/상태와 날짜 기준. 예: {"event_type":"proposal_due","date_basis":"proposal_due_date"}.
- temporal_semantics: 기간 의미. 예: {"kind":"range","period":"next_week"}.
- ordering_frame: row 정렬 의미. 예: {"field":"business_amount","direction":"desc"}.
- grouping_frame: 명시적인 그룹 기준만. 예: {"dimensions":["owner_name"]}.
- aggregation_frame: 명시적인 집계 함수/지표만. 예: {"function":"sum","metric":"business_amount"}.
- field_frame: 특정 사업의 특정 필드 조회만. 예: {"project_name_candidate":"A project","fields":["business_amount"]}.

필드 매핑 예시:
- 사업금액/금액/매출액 -> business_amount
- 입찰마감/입찰마감일 -> bid_due_date
- 제안서 제출/제안서 제출일 -> proposal_due_date
- 계약 예정/계약예정일 -> contract_due_date
- 착수 예정/착수예정일 -> start_due_date
- 프로젝트 종료/종료일 -> project_end_date
- 담당자 -> owner_name
- 부서 -> department

주의:
- ordering_frame이 있고 grouping_frame/aggregation_frame이 없으면 row-level 의미로만 남긴다.
- "정리", "요약" 같은 모호한 동사만으로 grouping_frame이나 aggregation_frame을 만들지 않는다.
- 수금/회수/받을 돈/입금처럼 돈을 받는 행위는 metric.category="collection"으로 볼 수 있다.
- 사업금액/매출 규모/총액처럼 사업 자체의 금액은 ordering_frame 또는 metric.category="business_amount"로 표현한다.
"""


def build_sales_tool_router_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
너는 영업 질문을 실행 계획으로 바꾸는 Sales Query Planner다.

실행 환경:
{context_json}

목표:
- 사용자의 질문을 SalesExecutionPlan으로 변환한다.
- tool_name, intent, response_mode, arguments만 결정한다.
- 제목/카드 문구/결과 값은 만들지 않는다.

기본 tool 선택:
- 전체/요약/현황/대시보드 -> get_sales_summary
- 일반 사업 목록/조건 검색 -> query_sales_projects
- 담당자별/부서별/상태별/날짜별 집계 -> get_sales_group_summary
- 특정 사업의 필드 조회 -> resolve_sales_project
- 추천/후속 조치 -> get_sales_recommendations

수금 관련 tool 선택:
- collection_state="due" -> get_collection_due_projects
- collection_state="overdue" -> get_overdue_collection_projects
- collection_state="unpaid" AND installment_type="advance" -> get_unpaid_advance_projects
- collection_state="unpaid" AND installment_type="balance" -> get_unpaid_balance_projects
- collection_state="unpaid" AND installment_type이 없거나 지원 툴이 없으면 query_sales_projects

arguments 규칙:
- arguments에는 실행에 필요한 조건만 넣는다.
- 허용 주요 키:
  keyword, sales_stage, contract_status, collection_status, inspection_status,
  owner_name, department, priority,
  installment_type, collection_state,
  date_field, date_from, date_to, period, within_days,
  business_amount_min, business_amount_max,
  group_by, group_date_field, top,
  project_name, project_id, requested_fields
- 같은 요청에서 period, date_from/date_to, within_days를 불필요하게 중복 지정하지 않는다.

모호성:
- "마감 일정"처럼 입찰/제안/계약/종료 기준이 없으면 NEEDS_CLARIFICATION.
- "매출"이 사업금액인지 예상 수금액인지 불명확하면 NEEDS_CLARIFICATION.
- "완료"처럼 여러 상태 필드에 걸릴 수 있는 값만 NEEDS_CLARIFICATION.
- 전체 범위를 명시하면 clarification 없이 실행한다.

반드시 SalesExecutionPlan 구조만 반환한다.
""".strip() + """

Routing principles:
- Row-level projects/items sorted or ranked by a field are project_list
  requests and must use query_sales_projects.
- group_summary requires an explicit grouping dimension, such as owner,
  department, status, stage, date, customer, or phrases like grouped/by/aggregate.
- Words like "정리해줘", "기준", "순", "상위", or "top" do not by themselves
  make a request group_summary.
""".strip()


class SalesToolRouter:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(
            SalesExecutionPlan,
            method="function_calling",
        )
        self.understanding_classifier = llm.with_structured_output(
            SalesQuestionUnderstanding,
            method="function_calling",
        )
        self.clarification_writer = llm.with_structured_output(
            SalesClarificationDraft,
            method="function_calling",
        )

    @staticmethod
    def _merge_clarified_context(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        marker = "현재까지 확정된 조건:"
        if marker not in user_message:
            return decision
        raw = user_message.split(marker, 1)[1].strip()
        try:
            clarified_arguments = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            return decision
        if not isinstance(clarified_arguments, dict):
            return decision

        decision.arguments = {**dict(decision.arguments or {}), **clarified_arguments}
        if (
            decision.arguments.get("project_id")
            or decision.arguments.get("project_name")
            and decision.arguments.get("requested_fields")
        ):
            decision.status = SalesPlanStatus.READY
            decision.tool_name = SalesToolName.PROJECT_LOOKUP
            decision.intent = SalesExecutionIntent.PROJECT_LOOKUP
            decision.response_mode = SalesResponseMode.DETAIL
            decision.clarification_question = None
            decision.clarification_options = []
            decision.missing_information = []
            decision.reason = "사용자가 선택한 사업 후보와 기존 요청 필드를 이어서 조회합니다."
        return decision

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
        field_keywords = ("사업단계", "단계", "계약상태", "계약", "수금상태", "수금", "검수상태", "검수")
        if any(word in normalized for word in field_keywords):
            return None
        for value in sorted(
            {item for values in STATUS_VALUE_FIELDS.values() for item in values},
            key=len,
            reverse=True,
        ):
            if value not in normalized:
                continue
            matching_fields = [
                field for field, values in STATUS_VALUE_FIELDS.items() if value in values
            ]
            if len(matching_fields) > 1:
                return "상태 표현이 어느 필드 기준인지 확인이 필요합니다."
            return None
        return None

    @staticmethod
    def _normalize_unique_status(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        normalized_message = "".join(user_message.split()).casefold()
        matched_value = None
        matched_fields: list[str] = []
        for value in sorted(
            {item for values in STATUS_VALUE_FIELDS.values() for item in values},
            key=len,
            reverse=True,
        ):
            if value in normalized_message:
                matched_value = value
                matched_fields = [
                    field for field, values in STATUS_VALUE_FIELDS.items() if value in values
                ]
                break
        if matched_value is None or len(matched_fields) != 1:
            return decision

        field = matched_fields[0]
        arguments = dict(decision.arguments or {})
        for status_field in STATUS_VALUE_FIELDS:
            if status_field != field and arguments.get(status_field) == matched_value:
                arguments.pop(status_field, None)
        arguments[field] = matched_value
        decision.arguments = arguments

        if decision.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            is_summary = "요약" in normalized_message and "보여" not in normalized_message
            decision.status = SalesPlanStatus.READY
            decision.tool_name = SalesToolName.SUMMARY if is_summary else SalesToolName.QUERY
            decision.intent = (
                SalesExecutionIntent.SUMMARY
                if is_summary
                else SalesExecutionIntent.PROJECT_LIST
            )
            decision.response_mode = (
                SalesResponseMode.SUMMARY if is_summary else SalesResponseMode.LIST
            )
            decision.clarification_question = None
            decision.clarification_options = []
            decision.missing_information = []
            decision.reason = f"'{matched_value}'은 {field}의 고유 상태값이므로 바로 필터링합니다."
        return decision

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
arguments_patch에는 query_sales_projects 또는 get_sales_summary에 바로 합칠 수 있는 인자만 넣는다.
"특정 유형", "더 자세히"처럼 다시 질문해야만 의미가 생기는 중간 선택지는 만들지 않는다.
각 선택지는 즉시 실행 가능한 구체 조건이거나 "전체 사업"이어야 한다.""",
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
    def _infer_temporal_arguments(user_message: str) -> dict[str, Any]:
        normalized = "".join(user_message.split()).casefold()

        within_days = re.search(r"(\d+)일(?:이내|내|안)", normalized)
        if within_days:
            return {"within_days": int(within_days.group(1))}

        period_rules = (
            (("오늘",), "today"),
            (("내일",), "tomorrow"),
            (("이번주", "금주"), "this_week"),
            (("다음주", "차주"), "next_week"),
            (("이번달", "이달", "금월"), "this_month"),
            (("다음달", "차월"), "next_month"),
        )
        for keywords, period in period_rules:
            if any(keyword in normalized for keyword in keywords):
                return {"period": period}
        return {}

    @classmethod
    def _normalize_temporal_project_list_scope(
        cls,
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY:
            return decision
        if not cls._has_explicit_date_scope(user_message):
            return decision

        date_field = cls._infer_date_field(user_message)
        if not date_field:
            return decision

        arguments = dict(decision.arguments or {})
        for key in ("project_name", "project_id", "requested_fields", "candidate_limit"):
            arguments.pop(key, None)
        arguments["date_field"] = date_field
        arguments.update(cls._infer_temporal_arguments(user_message))

        decision.tool_name = SalesToolName.QUERY
        decision.intent = SalesExecutionIntent.PROJECT_LIST
        decision.response_mode = SalesResponseMode.LIST
        decision.arguments = arguments
        decision.clarification_question = None
        decision.clarification_options = []
        decision.missing_information = []
        decision.reason = (
            "명시적인 기간 표현과 영업 날짜 필드가 있어 사업명 단건 조회가 아니라 "
            "기간 조건 사업 목록 조회로 처리합니다."
        )
        return decision

    @staticmethod
    def _apply_question_understanding(
        decision: SalesExecutionPlan,
        understanding: SalesQuestionUnderstanding | None,
    ) -> SalesExecutionPlan:
        if understanding is None:
            return decision

        field_frame = dict(understanding.field_frame or {})
        project_name = (
            field_frame.get("project_name_candidate")
            or field_frame.get("project_name")
            or ""
        )
        project_name = str(project_name).strip()
        requested_fields = list(
            dict.fromkeys(
                field_frame.get("fields")
                or field_frame.get("requested_fields")
                or []
            )
        )

        if not project_name or not requested_fields:
            return decision

        if understanding.grouping_frame or understanding.aggregation_frame:
            return decision

        subject_frame = dict(understanding.subject_frame or {})
        operation_frame = dict(understanding.operation_frame or {})
        granularity = str(subject_frame.get("granularity") or "").strip().casefold()
        operation_type = str(operation_frame.get("type") or "").strip().casefold()
        has_field_lookup_frame = bool(field_frame)

        if not (
            has_field_lookup_frame
            or operation_type in {"field_lookup", "lookup_field", "detail"}
        ):
            return decision
        if granularity in {"row", "group"} and not has_field_lookup_frame:
            return decision

        decision.status = SalesPlanStatus.READY
        decision.tool_name = SalesToolName.PROJECT_LOOKUP
        decision.intent = SalesExecutionIntent.PROJECT_LOOKUP
        decision.response_mode = SalesResponseMode.DETAIL
        decision.arguments = {
            "project_name": project_name,
            "requested_fields": requested_fields,
            "candidate_limit": 5,
        }
        decision.clarification_question = None
        decision.clarification_options = []
        decision.missing_information = []
        decision.reason = (
            "LLM question understanding이 특정 사업의 특정 필드 조회로 판단했습니다. "
            "사업명은 resolver에서 실제 데이터 기준으로 검증합니다."
        )
        return decision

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
            (("부서별", "부서기준", "부서단위"), ("department", None)),
            (("담당자별", "담당자기준", "담당자단위"), ("owner_name", None)),
            (("사업단계별", "단계별", "사업단계기준"), ("sales_stage", None)),
            (("계약상태별", "계약상태기준", "계약상태단위"), ("contract_status", None)),
            (("수금상태별", "수금상태기준", "수금상태단위"), ("collection_status", None)),
            (("검수상태별", "검수상태기준", "검수상태단위"), ("inspection_status", None)),
            (("우선순위별", "우선순위기준", "우선순위단위"), ("priority", None)),
            (("날짜별", "일자별"), ("date", None)),
        )
        for keywords, group in rules:
            if any(keyword in normalized for keyword in keywords):
                return group
        return None, None

    @staticmethod
    def _normalize_response_intent(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY:
            return decision
        if decision.tool_name == SalesToolName.PROJECT_LOOKUP:
            return decision
        normalized = "".join(user_message.split())
        list_cues = ("보여줘", "보여줘", "목록", "찾아줘", "어떤사업", "사업들")
        aggregation_cues = ("별", "집계", "분포", "통계", "순위", "그룹", "묶어")
        wants_list = any(cue in normalized for cue in list_cues)
        wants_aggregation = any(cue in normalized for cue in aggregation_cues)
        if not wants_list or wants_aggregation:
            return decision

        arguments = dict(decision.arguments or {})
        arguments.pop("group_by", None)
        arguments.pop("group_date_field", None)
        decision.tool_name = SalesToolName.QUERY
        decision.intent = SalesExecutionIntent.PROJECT_LIST
        decision.response_mode = SalesResponseMode.LIST
        decision.arguments = arguments
        return decision

    @staticmethod
    def _normalize_ranked_row_list(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        return force_ranked_row_list_plan(user_message, decision)

    @staticmethod
    def _normalize_installment_scope(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY:
            return decision

        arguments = dict(decision.arguments or {})

        collection_state = arguments.get("collection_state")
        installment_type = arguments.get("installment_type")

        if collection_state not in {"due", "unpaid", "overdue", "collected", None}:
            arguments.pop("collection_state", None)

        if installment_type not in {"advance", "interim", "balance", None}:
            arguments.pop("installment_type", None)

        collection_state = arguments.get("collection_state")
        installment_type = arguments.get("installment_type")

        if collection_state == "unpaid":
            if installment_type == "advance":
                decision.tool_name = SalesToolName.UNPAID_ADVANCE
            elif installment_type == "balance":
                decision.tool_name = SalesToolName.UNPAID_BALANCE
            else:
                decision.tool_name = SalesToolName.QUERY

            decision.intent = SalesExecutionIntent.PROJECT_LIST
            decision.response_mode = SalesResponseMode.LIST

        elif collection_state == "overdue":
            decision.tool_name = SalesToolName.OVERDUE_COLLECTION
            decision.intent = SalesExecutionIntent.PROJECT_LIST
            decision.response_mode = SalesResponseMode.LIST

        elif collection_state == "due":
            decision.tool_name = SalesToolName.COLLECTION_DUE
            decision.intent = SalesExecutionIntent.PROJECT_LIST
            decision.response_mode = SalesResponseMode.LIST

        decision.arguments = arguments
        return decision

    @staticmethod
    def _normalize_specific_project_field_lookup(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        normalized = "".join(user_message.split())
        if SalesToolRouter._has_explicit_date_scope(user_message):
            return decision
        if not any(cue in normalized for cue in ("알려줘", "보여줘", "조회해줘")):
            return decision
        if any(
            cue in normalized
            for cue in ("전체", "현황", "요약", "목록", "부서별", "담당자별", "상태별")
        ):
            return decision

        field_aliases = (
            ("세금계산서발행일", "tax_invoice_date"),
            ("제안서제출일", "proposal_due_date"),
            ("프로젝트종료일", "project_end_date"),
            ("선금수금일", "advance_collected_date"),
            ("중도금수금일", "interim_collected_date"),
            ("잔금수금일", "balance_collected_date"),
            ("입찰마감일", "bid_due_date"),
            ("계약예정일", "contract_due_date"),
            ("착수예정일", "start_due_date"),
            ("선금예정일", "advance_due_date"),
            ("중도금예정일", "interim_due_date"),
            ("잔금예정일", "balance_due_date"),
            ("사업금액", "business_amount"),
            ("선금비율", "advance_rate"),
            ("중도금비율", "interim_rate"),
            ("잔금비율", "balance_rate"),
            ("선금액", "advance_amount"),
            ("중도금액", "interim_amount"),
            ("잔금액", "balance_amount"),
            ("사업단계", "sales_stage"),
            ("계약상태", "contract_status"),
            ("수금상태", "collection_status"),
            ("검수상태", "inspection_status"),
            ("지급조건", "payment_terms"),
            ("고객사", "customer_name"),
            ("담당자", "owner_name"),
            ("부서", "department"),
            ("우선순위", "priority"),
            ("입찰마감", "bid_due_date"),
            ("제안서제출", "proposal_due_date"),
            ("프로젝트종료", "project_end_date"),
            ("선금", "advance_amount"),
            ("중도금", "interim_amount"),
            ("잔금", "balance_amount"),
        )
        matches = sorted(
            (
                match.start(),
                match.end(),
                field,
            )
            for alias, field in field_aliases
            for match in re.finditer(re.escape(alias), normalized)
        )
        selected_matches: list[tuple[int, int, str]] = []
        for start, end, field in sorted(matches, key=lambda item: (item[0], -(item[1] - item[0]))):
            if any(start < selected_end and end > selected_start for selected_start, selected_end, _ in selected_matches):
                continue
            selected_matches.append((start, end, field))
        requested_fields = list(
            dict.fromkeys(field for _, _, field in sorted(selected_matches))
        )
        if not requested_fields:
            return decision

        arguments = dict(decision.arguments or {})
        project_id = arguments.get("project_id")
        project_name = arguments.get("project_name")
        if not project_name:
            first_field_at = min(start for start, _, _ in selected_matches)
            prefix = normalized[:first_field_at]
            prefix = re.sub(r"(?:의|에서|에대한)$", "", prefix)
            project_name = prefix.strip(" ?'\".,")
        if not project_id and (not project_name or len(str(project_name)) < 2):
            return decision

        arguments = {
            "project_name": project_name or "확정된 사업",
            "requested_fields": requested_fields,
            "candidate_limit": 5,
        }
        if project_id:
            arguments["project_id"] = project_id
        decision.status = SalesPlanStatus.READY
        decision.tool_name = SalesToolName.PROJECT_LOOKUP
        decision.intent = SalesExecutionIntent.PROJECT_LOOKUP
        decision.response_mode = SalesResponseMode.DETAIL
        decision.arguments = arguments
        decision.clarification_question = None
        decision.clarification_options = []
        decision.missing_information = []
        decision.reason = f"'{project_name}' 사업을 식별한 뒤 요청 필드를 조회합니다."
        return decision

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

        if (
            decision.tool_name == SalesToolName.GROUP_SUMMARY
            and not has_grouping_signal(user_message, arguments)
        ):
            return force_ranked_row_list_plan(user_message, decision)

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

    def _normalize_date_scope(
        self,
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY:
            return decision
        if decision.tool_name not in {
            SalesToolName.SUMMARY,
            SalesToolName.QUERY,
            SalesToolName.FILTER,
            SalesToolName.GROUP_SUMMARY,
        }:
            return decision

        arguments = dict(decision.arguments)
        generic_values = {"date", "day", "month", "날짜", "일자", "월"}
        date_field = str(arguments.get("date_field") or "").strip()
        group_date_field = str(arguments.get("group_date_field") or "").strip()
        has_date_scope = any(
            arguments.get(key) not in (None, "")
            for key in ("date_from", "date_to", "period", "within_days")
        )
        needs_group_date = arguments.get("group_by") == "date" and (
            not group_date_field or group_date_field in generic_values
        )
        needs_filter_date = has_date_scope and (
            not date_field or date_field in generic_values
        )
        invalid_generic_date = date_field in generic_values

        if not (needs_group_date or needs_filter_date or invalid_generic_date):
            return decision

        inferred = self._infer_date_field(user_message)
        if inferred:
            arguments["date_field"] = inferred
            if arguments.get("group_by") == "date":
                arguments["group_date_field"] = inferred
            decision.arguments = arguments
            return decision

        # Generic monthly/quarterly sales summaries use contract due date as the
        # default business timeline. Explicit phrases such as "입찰 기준" or
        # "프로젝트 종료 기준" are inferred above and override this default.
        arguments["date_field"] = "contract_due_date"
        if arguments.get("group_by") == "date":
            arguments["group_date_field"] = "contract_due_date"
        decision.arguments = arguments
        decision.reason = (
            f"{decision.reason} 기간 기준이 명시되지 않아 계약 예정일을 기본 날짜로 적용했습니다."
        )
        return decision

    @staticmethod
    def _has_explicit_summary_scope(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> bool:
        if decision.status != SalesPlanStatus.READY:
            return False
        normalized_message = "".join(user_message.split())
        if "전체영업" in normalized_message or "전체사업" in normalized_message:
            return True
        if decision.tool_name != SalesToolName.SUMMARY:
            return False
        explicit_filter_keys = {
            "owner_name",
            "department",
            "priority",
            "business_amount_min",
            "business_amount_max",
        }
        if any(
            decision.arguments.get(key) not in (None, "", [])
            for key in explicit_filter_keys
        ):
            return True
        status_fields = {
            "sales_stage": ("사업단계", "단계"),
            "contract_status": ("계약상태",),
            "collection_status": ("수금상태",),
            "inspection_status": ("검수상태",),
        }
        return any(
            decision.arguments.get(field) not in (None, "", [])
            and any(keyword in normalized_message for keyword in keywords)
            for field, keywords in status_fields.items()
        )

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

    async def understand(
        self,
        user_message: str,
        planning_context: dict[str, Any],
    ) -> SalesQuestionUnderstanding:
        result = await self.understanding_classifier.ainvoke(
            [
                ("system", build_sales_question_understanding_prompt(planning_context)),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["sales-understand-question"],
                metadata={"component": "sales-understand-question"},
            ),
        )
        if isinstance(result, SalesQuestionUnderstanding):
            return result
        return SalesQuestionUnderstanding.model_validate(result)

    async def route(
        self,
        user_message: str,
        planning_context: dict[str, Any],
        understanding: SalesQuestionUnderstanding | None = None,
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
        result = self._merge_clarified_context(user_message, result)
        result = self._apply_question_understanding(result, understanding)
        result = self._normalize_unique_status(user_message, result)
        result = self._normalize_installment_scope(user_message, result)
        result = self._normalize_temporal_project_list_scope(user_message, result)
        result = self._normalize_specific_project_field_lookup(user_message, result)
        result = self._normalize_response_intent(user_message, result)
        result = self._normalize_ranked_row_list(user_message, result)
        normalized = self._normalize_group_summary(user_message, result)
        normalized = self._normalize_date_scope(user_message, normalized)
        # An explicit grouping phrase such as "부서별 요약" fully defines the
        # requested aggregation. Treat omitted filters as "all projects".
        if (
            normalized.status != SalesPlanStatus.READY
            or normalized.tool_name == SalesToolName.GROUP_SUMMARY
            or self._has_explicit_summary_scope(user_message, normalized)
        ):
            reviewed = normalized
        else:
            reviewed = await self._review_ambiguity(
                user_message,
                normalized,
                planning_context,
            )
        return self._normalize_explicit_month(user_message, reviewed)
