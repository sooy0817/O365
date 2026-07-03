import json
from typing import Any

from pydantic import BaseModel, Field

from app.observability.langfuse_tracing import get_langchain_config
from app.agent.domains.sales.slot_aliases import (
    classify_date_basis,
    date_basis_alias_prompt_lines,
    date_basis_prompt_lines,
    infer_date_basis_from_text,
    is_executable_date_field,
    requested_field_prompt_lines,
)


class SalesSlotPlan(BaseModel):
    filters: dict[str, Any] = Field(default_factory=dict)
    temporal_scope: dict[str, Any] = Field(default_factory=dict)
    temporal_hint: str | None = None
    group_by: str | None = None
    group_date_field: str | None = None
    project_name_candidate: str | None = None
    requested_fields: list[str] = Field(default_factory=list)
    aggregation: str | None = None
    metric: str | None = None
    date_basis: str | None = None
    collection_state: str | None = None
    requested_fields_confidence: float | None = None
    top: int | None = None
    sort_direction: str | None = None
    continue_previous_scope: bool = False


def normalize_sales_slot_plan(
    user_message: str,
    plan: SalesSlotPlan,
) -> SalesSlotPlan:
    plan.temporal_scope.pop("date_field", None)

    inferred_date_basis = infer_date_basis_from_text(user_message)
    if inferred_date_basis:
        plan.date_basis = inferred_date_basis

        if not plan.requested_fields and is_executable_date_field(inferred_date_basis):
            plan.requested_fields = [inferred_date_basis]

    filters = dict(plan.filters or {})
    collection_state = getattr(plan, "collection_state", None)

    if collection_state in {"unpaid", "uncollected", "overdue"}:
        filters["uncollected_only"] = True

    plan.temporal_scope["date_basis_type"] = classify_date_basis(plan.date_basis)

    plan.filters = filters
    return plan


SALES_SLOT_EXAMPLES = """
예시:
사용자: 중앙문화재단 컨설팅 사업 002의 입찰마감일 알려줘
반환:
{
  "filters": {},
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": "중앙문화재단 컨설팅 사업 002",
  "requested_fields": ["bid_due_date"],
  "aggregation": null,
  "metric": null,
  "date_basis": "bid_due_date",
  "collection_state": null,
  "continue_previous_scope": false
}

사용자: 국민데이터 클라우드 전환 사업의 사업금액 알려줘
반환:
{
  "filters": {},
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": "국민데이터 클라우드 전환 사업",
  "requested_fields": ["business_amount"],
  "aggregation": null,
  "metric": null,
  "date_basis": null,
  "collection_state": null,
  "continue_previous_scope": false
}

사용자: 한빛은행 AI 상담 구축 사업 담당자 누구야?
반환:
{
  "filters": {},
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": "한빛은행 AI 상담 구축 사업",
  "requested_fields": ["owner_name"],
  "aggregation": null,
  "metric": null,
  "date_basis": null,
  "collection_state": null,
  "continue_previous_scope": false
}

사용자: 3일 내 입찰 마감인 사업 알려줘
반환:
{
  "filters": {},
  "temporal_scope": {
    "within_days": 3
  },
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": null,
  "metric": null,
  "date_basis": "bid_due_date",
  "collection_state": null,
  "continue_previous_scope": false
}

사용자: 이번 달 계약 예정 사업 보여줘
반환:
{
  "filters": {},
  "temporal_scope": {
    "period": "this_month"
  },
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": null,
  "metric": null,
  "date_basis": "contract_due_date",
  "collection_state": null,
  "top": null,
  "sort_direction": null,
  "continue_previous_scope": false
}

???: ??? ??? ?? ?? ??? ????? 5?? ???
??:
{
  "filters": {
    "contract_status": "??"
  },
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": null,
  "metric": null,
  "date_basis": "contract_date",
  "collection_state": null,
  "top": 5,
  "sort_direction": "desc",
  "continue_previous_scope": false
}

사용자: 이번 달 사업금액 합계 알려줘
반환:
{
  "filters": {},
  "temporal_scope": {
    "period": "this_month"
  },
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": "sum",
  "metric": "business_amount",
  "date_basis": null,
  "collection_state": null,
  "continue_previous_scope": false
}

사용자: 진행중인 사업은 몇 건이야?
반환:
{
  "filters": {
    "contract_status": "진행중"
  },
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": "count",
  "metric": "project",
  "date_basis": null,
  "collection_state": null,
  "continue_previous_scope": false
}

사용자: 담당자별 사업금액 합계 보여줘
반환:
{
  "filters": {},
  "temporal_scope": {},
  "group_by": "owner_name",
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": "sum",
  "metric": "business_amount",
  "date_basis": null,
  "collection_state": null,
  "continue_previous_scope": false
}

사용자: 선금 못 받은 사업 보여줘
반환:
{
  "filters": {
    "installment_type": "advance"
  },
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": null,
  "metric": null,
  "date_basis": null,
  "collection_state": "unpaid",
  "continue_previous_scope": false
}

사용자: 선금 연체 사업 보여줘
반환:
{
  "filters": {
    "installment_type": "advance"
  },
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": null,
  "metric": null,
  "date_basis": null,
  "collection_state": "overdue",
  "continue_previous_scope": false
}

사용자: 수금 연체 사업 보여줘
반환:
{
  "filters": {
    "collection_status": "연체"
  },
  "temporal_scope": {},
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": null,
  "metric": null,
  "date_basis": null,
  "collection_state": null,
  "continue_previous_scope": false
}
"""


def build_sales_slot_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)

    return f"""
너는 영업 질문에서 실행 조건만 추출하는 Sales Slot Extractor다.

실행 환경:
{context_json}

반드시 SalesSlotPlan 구조로만 반환한다.
의도 분류는 하지 않는다.
tool 이름은 절대 고르지 않는다.

추출 대상:
- filters
- temporal_scope
- group_by
- group_date_field
- project_name_candidate
- requested_fields
- top
- sort_direction
- continue_previous_scope
- aggregation
- metric
- date_basis
- collection_state

중요 원칙:
- temporal_scope에는 기간 정보만 넣는다.
- temporal_hint에는 사용자가 말한 기간 표현을 짧게 보존한다.
- temporal_scope에는 date_field를 넣지 않는다.
- 날짜 기준 필드는 date_basis에 넣는다.
- 날짜 기준이 불명확하면 date_basis는 null로 둔다.
- "마감"만 있고 입찰/제안서/계약/종료 등 기준이 없으면 date_basis는 null이다.
- "입찰 마감", "계약 예정", "제안서 제출"처럼 기준이 명확하면 date_basis를 반드시 채운다.
- 특정 사업의 특정 정보를 묻는 경우 project_name_candidate와 requested_fields를 반드시 채운다.
- 특정 필드가 명시되지 않으면 requested_fields를 추정해서 채우지 않는다.
- requested_fields_confidence에는 requested_fields 추출 확신도를 0~1로 넣는다.
- project_name_candidate는 실제 존재 여부를 판단하지 않는다.
- 사업명이 정확하지 않거나 유사명일 수 있어도 사용자가 말한 사업명 후보 문자열을 그대로 넣는다.
- 완전 일치 여부와 유사 후보 판단은 resolve_sales_project 단계에서 한다.
- "~의 [필드명] 알려줘", "~ [필드명] 알려줘", "~ 담당자 누구야" 형태이면 필드명 앞의 문구를 project_name_candidate로 본다.
- collection_status 컬럼값으로 바로 표현 가능한 수금상태는 filters.collection_status에 넣는다.
- collection_status 허용값은 "연체", "수금전", "수금완료"다.
- collection_state는 날짜/수금일/회차를 조합해서 계산해야 하는 경우에만 사용한다.
- 선금/중도금/잔금 같은 회차 정보는 filters.installment_type에 넣는다.

사용 가능한 날짜 기준:
{date_basis_prompt_lines()}

날짜 기준 표현 매핑:
{date_basis_alias_prompt_lines()}

temporal_scope 예시:
- {{"period": "this_month"}}
- {{"period": "this_week"}}
- {{"period": "next_week"}}
- {{"within_days": 3}}

temporal_hint 예시:
- "올해 하반기"
- "연말까지"
- "다음 달 말"

filters 예시:
- {{"contract_status": "진행중"}}
- {{"business_amount_min": 100000000}}
- {{"owner_name": "홍길동"}}
- {{"department": "솔루션영업팀"}}
- {{"installment_type": "advance"}}
- {{"installment_type": "interim"}}
- {{"installment_type": "balance"}}

수금 상태 정규화:
- "수금 예정", "받을 예정", "입금 예정" -> collection_state="due"
- "미수", "못 받은", "안 받은", "아직 안 들어온", "미입금" -> collection_state="unpaid"
- "연체", "기한 지난", "예정일 지남", "예정일 지났는데 못 받은" -> collection_state="overdue"
- "수금 완료", "받은", "입금된", "들어온" -> collection_state="collected"

회차 표현 정규화:
- "선금" -> filters.installment_type="advance"
- "중도금" -> filters.installment_type="interim"
- "잔금" -> filters.installment_type="balance"

수금 상태 추출 예:
- "선금 못 받은 사업" -> collection_state="unpaid", filters.installment_type="advance"
- "선금 연체 사업" -> collection_state="overdue", filters.installment_type="advance"
- "수금 연체 사업" -> collection_state="overdue", filters.installment_type 없음
- "이번 달 선금 수금 예정" -> collection_state="due", filters.installment_type="advance", temporal_scope.period="this_month"

group_by 값:
- owner_name
- department
- sales_stage
- contract_status
- collection_status
- inspection_status
- priority
- date

requested_fields 매핑:
{requested_field_prompt_lines()}

집계 규칙:
- 금액/합계/총액/얼마 -> aggregation="sum"
- 평균 -> aggregation="avg"
- 건수/몇 건 -> aggregation="count"
- 수금 금액 -> metric="collection_amount"
- 사업금액/매출/계약금액 -> metric="business_amount"

continue_previous_scope 규칙:
- 직전 결과를 명확히 이어받는 표현이 있으면 true다.
- 예: 그중에서, 거기서, 방금 결과에서, 위 목록 중, 그 조건 그대로, 이어서
- 새로운 분석 주제, 전체/요약/현황/대시보드 요청은 false다.
- 참조 표현이 없으면 기본값은 false다.

{SALES_SLOT_EXAMPLES}
"""


class SalesSlotExtractor:
    def __init__(self, llm: Any):
        self.extractor = llm.with_structured_output(
            SalesSlotPlan,
            method="function_calling",
        )

    async def extract(
        self,
        user_message: str,
        planning_context: dict[str, Any],
    ) -> SalesSlotPlan:
        result = await self.extractor.ainvoke(
            [
                ("system", build_sales_slot_prompt(planning_context)),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["sales-slot-extractor"],
                metadata={"component": "sales-slot-extractor"},
            ),
        )

        if isinstance(result, SalesSlotPlan):
            return normalize_sales_slot_plan(user_message, result)

        plan = SalesSlotPlan.model_validate(result)
        return normalize_sales_slot_plan(user_message, plan)
