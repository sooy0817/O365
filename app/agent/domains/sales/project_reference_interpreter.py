import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.observability.langfuse_tracing import get_langchain_config


class SalesProjectReferenceInterpretation(BaseModel):
    reference_mode: Literal[
        "exact_project",
        "candidate_project",
        "related_projects",
        "no_project_reference",
    ]
    raw_project_phrase: str | None = None
    anchor_terms: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


def build_sales_project_reference_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
당신은 영업 질문에서 사업 참조를 해석하는 Sales Project Reference Interpreter입니다.

실행 환경:
{context_json}

반드시 SalesProjectReferenceInterpretation 구조로만 답하세요.

reference_mode 규칙:
- exact_project: 특정 사업 1건을 지칭한다고 볼 근거가 충분하다.
- candidate_project: 사업명처럼 보이는 표현은 있으나 경계가 애매하거나 특정 1건 확신이 낮다.
- related_projects: 특정 사업 1건이 아니라, 어떤 키워드/기관/주제와 관련된 사업 목록을 찾으려는 요청이다.
- no_project_reference: 사업명 또는 관련 사업 참조로 보기 어렵다.

중요 규칙:
- 사용자가 말한 표현에서 사업명 후보 경계를 최대한 보수적으로 잡는다.
- "A 사업의 담당자", "A 사업 자세히", "A 사업 금액"은 exact_project 또는 candidate_project 후보가 된다.
- "A와 관련된 사업", "A 관련 사업", "클라우드 전환 사업들"은 related_projects 후보가 된다.
- 사업명처럼 보이는 문자열이 있더라도 확신이 낮으면 candidate_project로 둔다.
- 존재 여부는 판단하지 않는다. 존재 여부와 유사도는 후속 resolver가 담당한다.
""".strip()


class SalesProjectReferenceInterpreter:
    def __init__(self, llm: Any):
        self.interpreter = llm.with_structured_output(
            SalesProjectReferenceInterpretation,
            method="function_calling",
        )

    async def interpret(
        self,
        *,
        user_message: str,
        planning_context: dict[str, Any],
        slot_frame: dict[str, Any],
    ) -> dict[str, Any]:
        input_payload = {
            "user_message": user_message,
            "project_name_candidate": slot_frame.get("project_name_candidate"),
            "requested_fields": slot_frame.get("requested_fields") or [],
            "intent_hint": (planning_context or {}).get("intent_hint"),
        }
        result = await self.interpreter.ainvoke(
            [
                ("system", build_sales_project_reference_prompt(planning_context)),
                ("user", json.dumps(input_payload, ensure_ascii=False, default=str)),
            ],
            config=get_langchain_config(
                tags=["sales-project-reference-interpreter"],
                metadata={"component": "sales-project-reference-interpreter"},
            ),
        )
        interpretation = (
            result
            if isinstance(result, SalesProjectReferenceInterpretation)
            else SalesProjectReferenceInterpretation.model_validate(result)
        )
        return interpretation.model_dump()
