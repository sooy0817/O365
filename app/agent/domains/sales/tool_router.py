from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.observability.langfuse_tracing import get_langchain_config


class SalesToolName(str, Enum):
    SUMMARY = "get_sales_summary"
    PIPELINE = "get_sales_pipeline_by_stage"
    OWNER_DASHBOARD = "get_owner_dashboard"
    PROJECT_DETAIL = "get_sales_project_detail"
    SEARCH = "search_sales_projects"
    FILTER = "filter_sales_projects"
    RECOMMENDATIONS = "get_sales_recommendations"
    AUTO = "auto"


class SalesToolDecision(BaseModel):
    tool_name: SalesToolName
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


def build_sales_tool_router_prompt() -> str:
    return """
사용자의 영업 질문을 실행할 Tool 하나로 분류한다.

분류 기준과 배타 조건:

1. get_sales_summary
- 전체 영업 현황, 종합 현황, 전체 요약, 영업 일정 요약처럼 전체 관점의 요약
- 계약/납품/수금 일정의 전체 건수 요약도 여기에 포함한다.
- "담당자", "담당자별", "사람별"이 명시되지 않았다면 담당자 대시보드를 선택하지 않는다.

2. get_sales_pipeline_by_stage
- "단계별", "영업단계별", "파이프라인", "단계 분포"가 명시된 집계
- 단일 단계의 사업 목록은 pipeline이 아니라 filter다.

3. get_owner_dashboard
- "담당자별 실적", "담당자별 비교", "영업사원별", "사람별 실적"처럼 사람별 집계를 명시한 경우만 선택한다.
- 특정 담당자의 사업 목록은 owner dashboard가 아니라 filter다.
- "요약"이라는 단어만으로 선택하지 않는다.

4. get_sales_project_detail
- project_id가 있거나 특정 사업 한 건, 방금 결과의 특정 항목을 자세히 요청한 경우

5. search_sales_projects
- 고객명, 사업명 또는 자유 키워드로 대상을 찾는 요청
- 상태, 담당자, 날짜, 금액 조건 조회는 search가 아니라 filter다.

6. filter_sales_projects
- 영업단계, 계약상태, 수금상태, 담당자, 계약/납품/수금 예정일, 연체, 예상매출, 미수금 조건
- 특정 기간의 계약·납품·수금 사업 목록
- 두 개 이상의 조회 조건을 조합한 요청

7. get_sales_recommendations
- 추천, 위험, 우선 대응, 챙겨야 할 일, 후속조치 요청

8. auto
- 한 질문에서 서로 다른 Tool 결과가 실제로 두 개 이상 필요한 다중 단계 요청
- 의도가 불명확해서 Tool 하나로 안전하게 제한할 수 없는 경우

우선순위:
- 특정 사업 상세 > 추천 > 명시적인 담당자별 집계 > 명시적인 단계별 집계
  > 구체적인 조회 조건 > 전체 요약
- "영업 일정 요약해줘"는 get_sales_summary다.
- "이번 달 계약 예정 사업 보여줘"는 filter_sales_projects다.
- "담당자별 영업 일정 요약해줘"는 get_owner_dashboard다.

반드시 SalesToolDecision 구조만 반환한다.
""".strip()


class SalesToolRouter:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(SalesToolDecision)

    @staticmethod
    def route_by_rule(user_message: str) -> SalesToolDecision | None:
        normalized = "".join(user_message.split()).casefold()
        owner_aggregate_terms = (
            "담당자별",
            "영업사원별",
            "사람별",
            "담당자실적",
            "담당자비교",
        )
        if any(term in normalized for term in owner_aggregate_terms):
            return SalesToolDecision(
                tool_name=SalesToolName.OWNER_DASHBOARD,
                confidence=1.0,
                reason="담당자 단위 집계를 명시한 질문",
            )

        if "단계별" in normalized or "파이프라인" in normalized:
            return SalesToolDecision(
                tool_name=SalesToolName.PIPELINE,
                confidence=1.0,
                reason="영업단계 단위 집계를 명시한 질문",
            )

        has_general_schedule_summary = "일정" in normalized and "요약" in normalized
        has_specific_schedule = any(
            term in normalized for term in ("계약", "납품", "수금")
        )
        if has_general_schedule_summary and not has_specific_schedule:
            return SalesToolDecision(
                tool_name=SalesToolName.SUMMARY,
                confidence=1.0,
                reason="특정 일정 조건이 없는 전체 영업 일정 요약",
            )

        return None

    async def route(self, user_message: str) -> SalesToolDecision:
        rule_decision = self.route_by_rule(user_message)
        if rule_decision is not None:
            return rule_decision

        result = await self.classifier.ainvoke(
            [
                ("system", build_sales_tool_router_prompt()),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["sales-tool-router"],
                metadata={"component": "sales-tool-router"},
            ),
        )
        if isinstance(result, SalesToolDecision):
            return result
        return SalesToolDecision.model_validate(result)
