from typing import Any, Literal

from pydantic import BaseModel, Field


class SalesClarificationOption(BaseModel):
    id: str
    label: str
    description: str | None = None
    arguments_patch: dict[str, Any] = Field(default_factory=dict)


class SalesSemanticPlan(BaseModel):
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

    filters: dict[str, Any] = Field(default_factory=dict)
    temporal_scope: dict[str, Any] = Field(default_factory=dict)

    group_by: str | None = None
    group_date_field: str | None = None

    project_name_candidate: str | None = None
    requested_fields: list[str] = Field(default_factory=list)

    ambiguities: list[str] = Field(default_factory=list)

    clarification_question: str | None = None
    clarification_options: list[SalesClarificationOption] = Field(default_factory=list)

    continue_previous_scope: bool = False
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str