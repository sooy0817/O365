# app/agent/domains/sales/question_models.py

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.agent.contracts import ClarificationOption


class SalesMetricSpec(BaseModel):
    category: str | None = None
    target: str | None = None
    aggregation: str | None = None
    timing: str | None = None


class SalesQuestionUnderstanding(BaseModel):
    interpretation: str | None = None
    subject_frame: dict[str, Any] = Field(default_factory=dict)
    operation_frame: dict[str, Any] = Field(default_factory=dict)
    event_frame: dict[str, Any] = Field(default_factory=dict)
    ordering_frame: dict[str, Any] = Field(default_factory=dict)
    grouping_frame: dict[str, Any] = Field(default_factory=dict)
    aggregation_frame: dict[str, Any] = Field(default_factory=dict)
    field_frame: dict[str, Any] = Field(default_factory=dict)
    temporal_semantics: dict[str, Any] = Field(default_factory=dict)
    metric: SalesMetricSpec = Field(default_factory=SalesMetricSpec)
    filters: dict[str, Any] = Field(default_factory=dict)
    temporal_scope: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = ""

    @field_validator(
        "subject_frame",
        "operation_frame",
        "event_frame",
        "ordering_frame",
        "grouping_frame",
        "aggregation_frame",
        "field_frame",
        "temporal_semantics",
        "filters",
        "temporal_scope",
        mode="before",
    )
    @classmethod
    def normalize_dicts(cls, value):
        return value or {}


class SalesAmbiguityReview(BaseModel):
    needs_clarification: bool
    reason: str = Field(min_length=1)
    question: str | None = None
    options: list[ClarificationOption] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)


class SalesClarificationDraft(BaseModel):
    question: str = Field(min_length=1)
    options: list[ClarificationOption] = Field(min_length=2, max_length=5)
