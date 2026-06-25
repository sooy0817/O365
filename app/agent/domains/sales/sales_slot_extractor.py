import json
from typing import Any

from pydantic import BaseModel, Field

from app.observability.langfuse_tracing import get_langchain_config


class SalesSlotPlan(BaseModel):
    filters: dict[str, Any] = Field(default_factory=dict)
    temporal_scope: dict[str, Any] = Field(default_factory=dict)
    group_by: str | None = None
    group_date_field: str | None = None
    project_name_candidate: str | None = None
    requested_fields: list[str] = Field(default_factory=list)
    aggregation: str | None = None
    metric: str | None = None
    date_basis: str | None = None
    continue_previous_scope: bool = False


SALES_SLOT_EXAMPLES = """
예시:
사용자: 이번 달 예상 수금액 알려줘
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
  "metric": "collection_amount",
  "date_basis": "collection_due",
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
  "continue_previous_scope": false
}

사용자: 이번 달 계약 예정 사업 보여줘
반환:
{
  "filters": {},
  "temporal_scope": {
    "period": "this_month",
    "date_field": "contract_due_date"
  },
  "group_by": null,
  "group_date_field": null,
  "project_name_candidate": null,
  "requested_fields": [],
  "aggregation": null,
  "metric": null,
  "date_basis": null,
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
- continue_previous_scope
- aggregation
- metric
- date_basis

주요 날짜 필드:
- bid_due_date: 입찰 마감일
- proposal_due_date: 제안서 제출일
- contract_due_date: 계약 예정일
- contract_date: 계약일
- start_due_date: 착수 예정일
- project_end_date: 프로젝트 종료일
- advance_due_date: 선금 예정일
- interim_due_date: 중도금 예정일
- balance_due_date: 잔금 예정일
- tax_invoice_date: 세금계산서 발행일

temporal_scope 예시:
- {{"period": "this_month"}}
- {{"period": "this_week"}}
- {{"period": "next_week"}}
- {{"within_days": 3}}
- {{"date_field": "bid_due_date", "period": "this_week"}}

filters 예시:
- {{"contract_status": "진행중"}}
- {{"business_amount_min": 100000000}}
- {{"owner_name": "홍길동"}}
- {{"department": "솔루션영업팀"}}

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
- 사업금액/금액/매출액 -> business_amount
- 입찰마감/입찰마감일 -> bid_due_date
- 제안서 제출/제안서 제출일 -> proposal_due_date
- 계약 예정/계약예정일 -> contract_due_date
- 프로젝트 종료/종료일 -> project_end_date
- 선금/선금액 -> advance_amount
- 중도금/중도금액 -> interim_amount
- 잔금/잔금액 -> balance_amount
- 담당자 -> owner_name
- 부서 -> department
- 계약상태 -> contract_status
- 수금상태 -> collection_status
- 검수상태 -> inspection_status

규칙:
- 사용자가 "이번 주", "이번 달", "3일 이내"처럼 기간을 말하면 temporal_scope에 period 또는 within_days를 넣는다.
- 날짜 기준이 명확하면 temporal_scope에 date_field를 함께 넣는다.
- 날짜 기준이 불명확하면 temporal_scope에는 기간만 넣고 date_field는 넣지 않는다.
- "마감"만 있는 경우 date_field는 넣지 않는다.
- "담당자별", "부서별", "상태별", "단계별"이면 group_by를 채운다.
- 특정 사업명이 보이면 project_name_candidate를 채운다.
continue_previous_scope는 사용자가 직전 결과를 명확히 이어받는 표현을 쓴 경우에만 true로 한다.

true 예시:
- 그중에서 진행중인 것만
- 거기서 담당자별로 나눠줘
- 방금 결과에서 1억 이상만
- 위 목록 중 이번 주 마감만
- 그 조건 그대로 합계 보여줘
- 이어서 상세 보여줘

false 예시:
- 전체 영업 현황 요약해줘
- 영업 현황 보여줘
- 이번 달 수금 예정 보여줘
- 계약 예정 사업 보여줘
- 사업 단계별 현황 보여줘
- 담당자별 실적 보여줘
- 조건 초기화
- 전체로 다시 보여줘

주의:
새로운 분석 주제, 전체/요약/현황/대시보드 요청은 절대 이전 scope를 이어받지 않는다.
사용자 발화에 '그중', '거기서', '방금', '위 결과', '이 조건 그대로', '이어성' 같은 참조 표현이 없으면 기본값은 false다.
- 사용자가 금액/합계/총액/얼마/평균/건수처럼 집계값을 물으면 aggregation을 채운다.
- 합계/총액/얼마/금액은 aggregation="sum"으로 둔다.
- 평균은 aggregation="avg"로 둔다.
- 건수/몇 건은 aggregation="count"로 둔다.
- 집계 대상이 수금이면 metric="collection_amount"로 둔다.
- 집계 대상이 사업금액/매출/계약금액이면 metric="business_amount"로 둔다.
- 수금 예정/예상 수금처럼 수금 예정일 기준이면 date_basis="collection_due"로 둔다.
- 기간이 있으면 temporal_scope에 period를 넣는다.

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
            return result

        return SalesSlotPlan.model_validate(result)