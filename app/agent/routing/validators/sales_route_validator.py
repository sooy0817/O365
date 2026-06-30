import json
import os
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.agent.contracts import AgentDomain
from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


class RouteDomainValidation(BaseModel):
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


def build_sales_route_validation_prompt(active_domain: AgentDomain | None) -> str:
    active = active_domain.value if active_domain else "NONE"
    return f"""
당신은 사용자 질문이 SALES 도메인으로 가야 하는지 검증하는 validator입니다.

현재 활성 도메인: {active}

SALES 도메인이 처리하는 대표 요청:
- 영업 사업 목록 조회
- 영업 현황 요약
- 담당자별/부서별/상태별/날짜별 집계
- 특정 사업 상세 정보 조회
- 미수금, 수금 예정, 계약 예정, 입찰 마감, 프로젝트 종료 예정
- 영업 추천

낮게 점수 주어야 하는 요청:
- SharePoint 리스트 자체의 목록
- 특정 팀이 가진 리스트 목록
- 리스트 컬럼/항목 원본 조회

반드시 confidence와 reason만 반환하세요.
""".strip()


class SalesRouteValidator:
    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.classifier = self.llm.with_structured_output(
            RouteDomainValidation,
            method="function_calling",
        )

    async def score(
        self,
        *,
        user_message: str,
        active_domain: AgentDomain | None,
    ) -> tuple[float, str]:
        result = await self.classifier.ainvoke(
            [
                ("system", build_sales_route_validation_prompt(active_domain)),
                ("user", json.dumps({"user_message": user_message}, ensure_ascii=False)),
            ],
            config=get_langchain_config(
                tags=["route-validator", "sales"],
                metadata={"component": "sales-route-validator"},
            ),
        )
        if isinstance(result, RouteDomainValidation):
            return result.confidence, result.reason
        validated = RouteDomainValidation.model_validate(result)
        return validated.confidence, validated.reason
