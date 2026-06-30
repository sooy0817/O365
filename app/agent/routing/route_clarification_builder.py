import json
import os
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.agent.contracts import ClarificationOption, DomainCandidateScore
from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


class RouteClarificationQuestion(BaseModel):
    question: str = Field(min_length=1)


def _domain_label(domain: str) -> tuple[str, str]:
    if domain == "SALES":
        return "영업 사업 목록", "영업 데이터 기준 사업 목록이나 현황을 조회합니다."
    if domain == "LISTS":
        return "SharePoint 리스트 목록", "사이트 안에 있는 리스트 자체의 목록을 보여줍니다."
    return domain, f"{domain} 도메인으로 처리합니다."


def build_route_question_prompt() -> str:
    return """
당신은 도메인 라우팅이 애매할 때 사용자에게 추가 질문 한 문장을 만드는 assistant입니다.

목표:
- 후보 도메인들의 차이를 사용자가 이해하기 쉽게 한 문장으로 묻습니다.
- 질문은 짧고 자연스러워야 합니다.
- 옵션 후보의 label/description을 참고하되 그대로 복붙하지 말고 자연스럽게 표현합니다.
- 반드시 RouteClarificationQuestion 구조만 반환합니다.
""".strip()


class RouteClarificationBuilder:
    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.classifier = self.llm.with_structured_output(
            RouteClarificationQuestion,
            method="function_calling",
        )

    async def build(
        self,
        *,
        user_message: str,
        candidates: list[DomainCandidateScore],
    ) -> RouteClarificationQuestion:
        options = [
            {
                "domain": candidate.domain.value,
                "label": _domain_label(candidate.domain.value)[0],
                "description": _domain_label(candidate.domain.value)[1],
                "reason": candidate.reason,
            }
            for candidate in candidates
        ]
        result = await self.classifier.ainvoke(
            [
                ("system", build_route_question_prompt()),
                ("user", json.dumps({"user_message": user_message, "candidates": options}, ensure_ascii=False)),
            ],
            config=get_langchain_config(
                tags=["route-clarification-builder"],
                metadata={"component": "route-clarification-builder"},
            ),
        )
        if isinstance(result, RouteClarificationQuestion):
            return result
        return RouteClarificationQuestion.model_validate(result)

    @staticmethod
    def build_options(candidates: list[DomainCandidateScore]) -> list[ClarificationOption]:
        options: list[ClarificationOption] = []
        for candidate in candidates[:2]:
            label, description = _domain_label(candidate.domain.value)
            options.append(
                ClarificationOption(
                    id=candidate.domain.value,
                    label=label,
                    description=description,
                    arguments_patch={"selected_domain": candidate.domain.value},
                )
            )
        return options
