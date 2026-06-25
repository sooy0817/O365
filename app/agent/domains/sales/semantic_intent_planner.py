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
    ambiguities: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


def build_sales_intent_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)

    return f"""
너는 영업 질문의 의도를 분류하는 Sales Intent Planner다.

실행 환경:
{context_json}

반드시 SalesIntentPlan 구조로만 반환한다.
tool 이름은 절대 고르지 않는다.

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
- 의도는 동사보다 사용자가 원하는 반환 형태를 우선해서 판단한다.
- 사용자가 단일 값, 합계, 총액, 평균, 비율, 건수, 금액, 얼마인지를 묻는 경우 summary다.
- "금액 알려줘", "얼마야", "총 얼마", "합계", "평균", "몇 건"은 summary다.
- 사용자가 개별 사업 목록, 대상 사업, 어떤 사업, 리스트, 보여줘를 요구하면 project_list다.
- 단, "보여줘/알려줘"가 있어도 대상이 금액/합계/총액/평균/건수이면 summary다.
- "담당자별", "부서별", "상태별", "단계별", "월별", "날짜별"처럼 기준별로 묶으라는 요청은 group_summary다.
- 특정 사업 하나의 금액/일정/담당자/상태를 묻는 질문은 project_field다.
- "추천", "위험", "확인해야 할 것", "우선순위"는 recommendation이다.
- "예상", "예정"은 단독으로 의도를 결정하지 않는다. 함께 나온 대상이 금액/합계이면 summary, 사업/목록이면 project_list다.
- 기간이 명확해도 기준 필드가 불명확하고 실행에 필요한 필드가 부족하면 clarification이다.
- "마감"만 있고 입찰/제안/계약/종료/수금 기준이 없으며 사업 목록을 요청하면 clarification이다.
- "매출" 기준이 사업금액인지 수금 예정/실수금인지 불명확하고 집계 기준이 필요한 경우 clarification이다.
- 모호하지 않으면 ambiguities는 빈 배열로 둔다.
- 모호하면 intent="clarification", response_mode="clarification"으로 둔다.
- confidence는 0.0~1.0 사이 숫자로 둔다.
- reason은 한국어 한 문장으로 작성한다.

예시:
사용자: 진행중이고 1억 이상인 사업 보여줘
반환:
{{
  "response_shape": "project_list",
  "intent": "project_list",
  "response_mode": "list",
  "ambiguities": [],
  "confidence": 0.9,
  "reason": "사용자가 조건에 맞는 사업 목록 조회를 요청했습니다."
}}

사용자: 담당자별 매출 보여줘
반환:
{{
  "response_shape": "group_summary",
  "intent": "group_summary",
  "response_mode": "group_summary",
  "ambiguities": [],
  "confidence": 0.9,
  "reason": "사용자가 담당자 기준으로 매출 현황을 묶어 보려는 요청입니다."
}}

사용자: 이번 주 마감되는 사업 보여줘
반환:
{{
  "response_shape": "clarification",
  "intent": "clarification",
  "response_mode": "clarification",
  "ambiguities": ["마감 기준 날짜 필드가 불명확합니다."],
  "confidence": 0.75,
  "reason": "기간은 명확하지만 어떤 날짜 필드 기준의 마감인지 확인이 필요합니다."
}}

사용자: 이번 달 예상 수금액 알려줘
반환:
{{
  "response_shape": "summary",
  "intent": "summary",
  "response_mode": "summary",
  "ambiguities": [],
  "confidence": 0.9,
  "reason": "사용자가 이번 달 기준 예상 수금액이라는 집계값을 요청했습니다."
}}
"""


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