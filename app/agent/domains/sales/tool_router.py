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
    PIPELINE = "get_sales_pipeline_by_stage"
    OWNER_DASHBOARD = "get_owner_dashboard"
    PROJECT_DETAIL = "get_sales_project_detail"
    SEARCH = "search_sales_projects"
    FILTER = "filter_sales_projects"
    RECOMMENDATIONS = "get_sales_recommendations"
    AUTO = "auto"


class SalesPlanStatus(str, Enum):
    READY = "READY"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    UNSUPPORTED = "UNSUPPORTED"


class SalesToolDecision(BaseModel):
    status: SalesPlanStatus = SalesPlanStatus.READY
    tool_name: SalesToolName | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)
    response_lead: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    clarification_options: list[ClarificationOption] = Field(default_factory=list)
    allow_free_text: bool = True

    @model_validator(mode="after")
    def validate_clarification(self):
        if self.status == SalesPlanStatus.READY and self.tool_name is None:
            raise ValueError("Ready plan requires a target tool")
        if self.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            if self.tool_name is None:
                raise ValueError("Clarification requires a target tool")
            if not self.clarification_question:
                raise ValueError("Clarification requires a question")
            if len(self.clarification_options) < 2:
                raise ValueError("Clarification requires at least two options")
        return self


def build_sales_tool_router_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
너는 영업 질문을 실행 가능한 계획으로 바꾸는 Sales Query Planner다.

실행 환경:
{context_json}

판단 순서:
1. 질문이 실제 Tool과 Lists 컬럼으로 바로 처리 가능한지 판단한다.
2. 가능하면 READY와 정확한 tool_name을 반환한다.
3. 의도를 확정하는 데 사용자 정보가 필요하면 NEEDS_CLARIFICATION을 반환한다.
4. 실제 컬럼이나 Tool이 없어 처리할 수 없으면 UNSUPPORTED를 반환한다.

Clarification 규칙:
- 질문 문구와 선택지는 사용자의 표현과 현재 실행 환경을 바탕으로 직접 작성한다.
- 고정된 질문 문구를 반복하지 않는다.
- 실제 available_columns와 tool_schemas에 존재하는 기능만 선택지로 제시한다.
- 선택지는 2~6개이며 서로 겹치지 않게 만든다.
- 각 선택지의 arguments_patch에는 선택으로 확정되는 의미나 Tool 인자를 넣는다.
- 여러 정보가 빠졌다면 가장 중요한 한 가지를 먼저 질문한다.
- 사용자의 추가 답변으로 해결할 수 없는 경우 clarification을 만들지 말고 UNSUPPORTED로 처리한다.
- 질문이 명확하지만 결과가 없을 가능성은 clarification 사유가 아니다.

Tool 선택 기준:
- 전체·종합 요약은 get_sales_summary다.
- 명시적인 단계별 집계는 get_sales_pipeline_by_stage다.
- 명시적인 담당자별 집계만 get_owner_dashboard다.
- 특정 project_id 또는 한 사업의 상세는 get_sales_project_detail이다.
- 고객명·사업명·자유 키워드 검색은 search_sales_projects다.
- 상태·담당자·날짜·금액 조건과 마감 일정 조회는 filter_sales_projects다.
- 위험·추천·후속조치 분석은 get_sales_recommendations다.
- 실제로 여러 Tool이 필요한 요청만 auto를 사용한다.

응답 안내 문장:
- READY이면 사용자의 질문을 자연스럽게 반영한 response_lead를 한 문장으로 작성한다.
- 예: "납품 완료된 사업은 다음과 같습니다."
- 예: "이번 달 계약 예정 사업 현황은 다음과 같습니다."
- 결과에 포함될 실제 건수나 금액을 미리 추측하지 않는다.
- "다음과 같습니다", "조회 결과입니다"처럼 뒤에 구조화된 카드가 이어짐을 알 수 있게 쓴다.

중요:
- tool_name과 arguments_patch의 키는 제공된 tool_schemas를 근거로 작성한다.
- Lists에 없는 날짜 종류를 만들어내지 않는다.
- 사용자가 말하지 않은 날짜 범위나 금액 기준을 임의로 가정하지 않는다.
- READY일 때 arguments는 추출 가능한 Tool 인자를 담되, 이후 실행 Agent가 최종 검증한다.

반드시 SalesToolDecision 구조만 반환한다.
""".strip()


class SalesToolRouter:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(
            SalesToolDecision,
            method="function_calling",
        )

    @staticmethod
    def _month_range(year: int, month: int) -> tuple[str, str]:
        start = date(year, month, 1)
        if month == 12:
            end = date(year + 1, 1, 1) - timedelta(days=1)
        else:
            end = date(year, month + 1, 1) - timedelta(days=1)
        return start.isoformat(), end.isoformat()

    def _normalize_explicit_month(self, user_message: str, decision: SalesToolDecision) -> SalesToolDecision:
        if decision.status != SalesPlanStatus.READY or decision.tool_name is None:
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

        month_field_prefixes = [
            ("계약", "contract_due"),
            ("납품", "delivery_due"),
            ("수금", "payment_due"),
            ("입찰", "bid_due"),
            ("제안", "proposal_due"),
            ("종료", "project_end"),
        ]
        matched_prefixes = [
            prefix for keyword, prefix in month_field_prefixes if keyword in user_message
        ]

        if len(matched_prefixes) != 1:
            return decision

        prefix = matched_prefixes[0]
        arguments.pop(f"{prefix}_period", None)
        arguments.pop(f"{prefix}_within_days", None)
        arguments[f"{prefix}_from"] = start
        arguments[f"{prefix}_to"] = end
        decision.arguments = arguments
        return decision

    async def route(
        self,
        user_message: str,
        planning_context: dict[str, Any],
    ) -> SalesToolDecision:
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
        if isinstance(result, SalesToolDecision):
            return self._normalize_explicit_month(user_message, result)

        normalized = SalesToolDecision.model_validate(result)
        return self._normalize_explicit_month(user_message, normalized)
