import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.observability.langfuse_tracing import get_langchain_config


class SalesCapabilityReview(BaseModel):
    status: Literal["single", "composite", "needs_clarification", "unsupported"]
    strategy: Literal[
        "standard_execution",
        "summary_payload_compose",
        "clarify",
        "unsupported",
    ]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)
    missing_information: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    requested_metrics: list[str] = Field(default_factory=list)
    compose_operator: Literal["sum", "difference", "ratio", "compare", "none"] = "none"


def build_sales_capability_review_prompt(planning_context: dict[str, Any]) -> str:
    context_json = json.dumps(planning_context, ensure_ascii=False, default=str)
    return f"""
You are the Sales Capability Review layer.

Execution context:
{context_json}

Your job:
- Decide whether the user's request can be handled by current sales capabilities.
- Do not invent unsupported tools, fields, or calculations.
- Distinguish between:
  - single: one standard execution path is enough
  - composite: can be answered by combining supported metrics/results
  - needs_clarification: user intent could be supported, but key information is missing
  - unsupported: current capabilities do not support this request safely

Available strategies:
- standard_execution: normal single-tool path
- summary_payload_compose: execute summary and compose supported metrics from its payload
- clarify: ask the user for required missing information
- unsupported: reject safely instead of guessing

Important:
- Favor composite only when the requested metrics and operator can be supported by the declared capability registry.
- The currently implemented composite executor can only compose metrics that come from one summary payload.
- If the user asks for multiple numeric metrics together, extract requested_metrics and compose_operator.
- If the request asks for a new analytic concept not present in capabilities, choose unsupported.
- If a time period or basis is required before any trustworthy answer is possible, choose needs_clarification.
- Return only the SalesCapabilityReview schema.
""".strip()


class SalesCapabilityReviewer:
    def __init__(self, llm: Any):
        self.classifier = llm.with_structured_output(
            SalesCapabilityReview,
            method="function_calling",
        )

    async def review(
        self,
        *,
        user_message: str,
        planning_context: dict[str, Any],
        evidence: dict[str, Any],
    ) -> SalesCapabilityReview:
        result = await self.classifier.ainvoke(
            [
                ("system", build_sales_capability_review_prompt(planning_context)),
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
                tags=["sales-capability-review"],
                metadata={"component": "sales-capability-review"},
            ),
        )

        if isinstance(result, SalesCapabilityReview):
            return result

        return SalesCapabilityReview.model_validate(result)
