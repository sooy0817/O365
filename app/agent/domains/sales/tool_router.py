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
    SalesQuestionResponseShape,
    SalesMetricSpec,
    SalesQuestionUnderstanding,
    SalesAmbiguityReview,
    SalesClarificationDraft,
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

목표:
- 사용자가 원하는 응답 형태(response_shape)를 판단한다.
- 특정 사업의 특정 값을 묻는 경우 project_name_candidate와 requested_fields를 추출한다.
- 기간/상태/금액 조건 기반 목록 조회는 project_list로 둔다.
- 실제 사업명이 존재하는지는 판단하지 않는다. 사업명 검증은 이후 resolver가 수행한다.

response_shape 기준:
- direct_metric_answer: 사용자가 사업 목록이 아니라 숫자/금액/건수 같은 하나의 지표 값을 직접 묻는 질문
- project_field_answer: 특정 사업 후보 하나의 특정 필드 값을 묻는 질문
- project_list: 기간/상태/금액/담당자 등 조건에 맞는 여러 사업을 묻는 질문
- summary: 전체 또는 조건 범위의 종합 요약을 묻는 질문
- group_summary: 담당자/부서/상태/날짜 등 기준으로 묶어서 보는 질문
- recommendation: 추천/챙길 일/후속 조치 요청
- clarification: 질문만으로 필수 기준이 부족한 경우
- unknown: 판단 어려움

requested_fields 예시:
- 사업금액/금액/매출액 -> business_amount
- 입찰마감/입찰마감일 -> bid_due_date
- 제안서 제출/제안서 제출일 -> proposal_due_date
- 계약 예정/계약예정일 -> contract_due_date
- 착수 예정/착수예정일 -> start_due_date
- 프로젝트 종료/종료일 -> project_end_date
- 선금/선금액 -> advance_amount
- 중도금/중도금액 -> interim_amount
- 잔금/잔금액 -> balance_amount
- 담당자 -> owner_name
- 부서 -> department
- 계약상태 -> contract_status
- 수금상태 -> collection_status
- 검수상태 -> inspection_status

metric 구조:
- category: collection, contract, business_amount, profit, unpaid, count, unknown 중 의미상 가까운 축
- target: expected_amount, completed_amount, overdue_amount, total_amount, average_amount, project_count, unknown 중 가까운 축
- aggregation: sum, avg, count, max, min, none 중 하나
- timing: 예정/예상 성격이면 expected, 이미 발생/완료된 성격이면 completed, 연체/미수 성격이면 overdue, 불명확하면 unknown

주의:
- project_name_candidate는 사용자가 말한 사업명 후보를 원문에 가깝게 추출한다.
- 수금/회수/받을 돈/입금처럼 돈을 받는 행위에 대한 질문은 collection category로 본다.
- 계약/계약 예정 금액처럼 계약 기준 금액은 contract category로 본다.
- 사업금액/매출 규모/총액처럼 사업 자체의 금액은 business_amount category로 본다.
"""


def build_sales_tool_router_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
너는 영업 질문을 실행 계획으로 바꾸는 Sales Query Planner다.

실행 환경:
{context_json}

대화 연속성:
- 실행 환경의 previous_query_context는 같은 대화에서 직전에 성공한 영업 조회 조건이다.
- 사용자가 "이번 달만", "입찰 기준으로", "솔루션영업팀만", "금액은 1억 이상"처럼
  직전 결과를 좁히거나 조건을 추가하면 continue_previous_scope=true로 설정한다.
- 완전히 새로운 질문, "전체로 다시", "조건 초기화" 요청이면 continue_previous_scope=false로 설정한다.
직전 결과를 좁히거나 조건을 추가하는 경우라도, 사용자가 직전 결과를 참조한다는 표현이 명확할 때만 continue_previous_scope=true로 설정한다.

true는 다음과 같은 참조어가 있을 때만 허용한다:
- 그중
- 거기서
- 방금 결과
- 위 결과
- 이전 조건
- 그 조건 그대로
- 여기서
- 이어서
- 더 좁혀서
- 방금 목록에서

다음 요청은 항상 continue_previous_scope=false다:
- 전체 영업 현황 요약
- 전체 현황
- 영업 요약
- 대시보드
- 사업 단계별 현황
- 계약 상태별 현황
- 담당자별 실적
- 이번 달/이번 주/오늘 등 새 기간이 명시된 독립 질문
- 후속 요청일 때 현재 질문에서 새로 말한 조건만 arguments에 넣어도 된다. 그래프가 이전 조건과 AND로 병합한다.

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
- "보여줘", "목록", "찾아줘", "어떤 사업"은 명시적인 "~별/집계/분포/통계"가 없는 한
  query_sales_projects와 list 응답을 사용한다. 필터 필드명이 등장했다는 이유만으로 group_by하지 않는다.
- 입찰/제안/계약/수금/종료 일정, 미수금, 담당자·부서별 매출처럼 실행 환경에 정확한 전용 tool이 있으면 해당 tool을 선택할 수 있다.
- 특정 project_id로 한 사업 전체 상세 -> get_sales_project_detail
- 사업명을 말하고 그 사업의 금액, 일정, 담당자, 상태 등 일부 필드를 질문 -> resolve_sales_project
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
- resolve_sales_project에는 project_name, requested_fields와 확정된 경우 project_id를 넣는다.
- 같은 요청에서 period와 date_from/date_to와 within_days를 불필요하게 중복 지정하지 않는다.

모호성 판단:
- 실제 상태값은 사업 단계={list(SALES_STAGE_VALUES)}, 계약 상태={list(CONTRACT_STATUS_VALUES)},
  수금 상태={list(COLLECTION_STATUS_VALUES)}, 검수 상태={list(INSPECTION_STATUS_VALUES)}다.
- 상태값이 한 필드에만 존재하면 그 필드로 바로 필터링한다. 예: "진행중"은 계약 상태,
  "수행중"은 사업 단계, "연체"는 수금 상태다.
- "완료"처럼 둘 이상의 필드에 실제로 존재하는 상태값만 clarification한다.
- "마감 일정"이 입찰, 제안서 제출, 계약 예정, 프로젝트 종료 중 무엇인지 불명확하면 clarification이다.
- "매출"이 사업금액인지 예상 수금액인지 불명확하면 clarification이다.
- "전체 영업 현황", "전체 사업"처럼 전체 범위를 명시하면 모든 사업을 뜻하므로 clarification 없이 실행한다.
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
        if (
            understanding.response_shape
            != SalesQuestionResponseShape.PROJECT_FIELD_ANSWER
        ):
            return decision

        project_name = (understanding.project_name_candidate or "").strip()
        requested_fields = list(dict.fromkeys(understanding.requested_fields or []))
        if not project_name or not requested_fields:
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
    def _normalize_installment_scope(
        user_message: str,
        decision: SalesExecutionPlan,
    ) -> SalesExecutionPlan:
        if decision.status != SalesPlanStatus.READY:
            return decision

        normalized = "".join(user_message.split())
        arguments = dict(decision.arguments or {})
        installment_type = None
        if "선금" in normalized:
            installment_type = "advance"
        elif "중도금" in normalized:
            installment_type = "interim"
        elif "잔금" in normalized:
            installment_type = "balance"

        unpaid_cues = ("못받", "못 받은", "미수", "안들어", "안 들어", "수금안", "수금 안")
        if installment_type and any(cue in normalized for cue in unpaid_cues):
            arguments["installment_type"] = installment_type
            arguments["uncollected_only"] = True
            decision.tool_name = SalesToolName.QUERY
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
