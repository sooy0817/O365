import json
from typing import Any

from pydantic import BaseModel, Field

from app.observability.langfuse_tracing import get_langchain_config


class SalesResponseMessage(BaseModel):
    response_message: str = Field(min_length=1)


def build_sales_response_message_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
You are the Sales Response Message Builder.

Execution context:
{context_json}

Your job:
- Write a short user-facing Korean response message for the sales query result.
- Base the message on the user's request, query arguments, and returned payload.
- Use natural business Korean.
- Never expose internal slot names or implementation keys such as collection_due, date_basis, metric, payload_type, filters, or tool names.
- Convert internal concepts into user-friendly wording. For example, collection_due should be described as a scheduled collection date or expected collection period, not as the raw key.
- If a time range exists, mention it naturally only when it helps the answer.
- Keep it concise: usually 1-2 sentences.
- Do not invent numbers, fields, or filters that are not present in the evidence.
- If the payload already contains a clear metric result, summarize it in plain language.
- If the payload is a project list or card-style list, do not restate each project in the message.
- Prefer a short lead such as what 기준으로 정렬/조회했는지 and how many items are shown.

Return only the SalesResponseMessage schema.
""".strip()


class SalesResponseMessageBuilder:
    def __init__(self, llm: Any):
        self.builder = (
            llm.with_structured_output(
                SalesResponseMessage,
                method="function_calling",
            )
            if llm is not None
            else None
        )

    async def build(
        self,
        *,
        user_message: str,
        planning_context: dict[str, Any],
        evidence: dict[str, Any],
    ) -> str | None:
        if self.builder is None:
            return None

        result = await self.builder.ainvoke(
            [
                ("system", build_sales_response_message_prompt(planning_context)),
                (
                    "user",
                    json.dumps(
                        {
                            "user_message": user_message,
                            "evidence": evidence,
                        },
                        ensure_ascii=False,
                        default=str,
                    ),
                ),
            ],
            config=get_langchain_config(
                tags=["sales-response-message"],
                metadata={"component": "sales-response-message"},
            ),
        )

        if isinstance(result, SalesResponseMessage):
            return result.response_message.strip()

        return SalesResponseMessage.model_validate(result).response_message.strip()
