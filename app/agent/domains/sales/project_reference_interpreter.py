import json
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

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

    @field_validator("anchor_terms", mode="before")
    @classmethod
    def _coerce_anchor_terms(cls, value: Any) -> list[str]:
        if value in (None, "", False):
            return []
        if isinstance(value, list):
            return [str(item) for item in value if item not in (None, "")]
        return [str(value)]


def build_sales_project_reference_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
You are the Sales Project Reference Interpreter.

Execution context:
{context_json}

Return only the SalesProjectReferenceInterpretation schema.

reference_mode rules:
- exact_project: the user is clearly asking about one specific project.
- candidate_project: the text looks like a project name candidate, but confidence is not high enough.
- related_projects: the user is asking for a list of projects related to a topic, organization, or theme.
- no_project_reference: the message is not actually referring to a project name or related-project topic.

Important rules:
- Be conservative about extracting project-like phrases.
- "A 사업의 담당자", "A 사업 금액", "A 사업 일정" usually indicate exact_project or candidate_project.
- "A 관련 사업", "A와 관련된 사업", "클라우드 전환 사업들" usually indicate related_projects.
- Phrases like "입찰 마감이었던 사업", "계약 예정 사업", "종료 예정 사업", "수금 예정 사업" are not project names.
  They are structured filter phrases tied to date or status columns, so prefer no_project_reference.
- If the evidence already indicates a concrete date basis or date field such as bid_due_date,
  contract_due_date, project_end_date, or collection_due, and the user is asking for plural results,
  prefer no_project_reference over related_projects unless there is a strong named entity or topic.
- Do not invent a project reference just because the word "사업" appears.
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
            "date_basis": slot_frame.get("date_basis"),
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
