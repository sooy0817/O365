# app/agent/domains/sales/question_models.py

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.agent.contracts import ClarificationOption


class SalesQuestionResponseShape(str, Enum):
    DIRECT_METRIC_ANSWER = "direct_metric_answer"
    PROJECT_FIELD_ANSWER = "project_field_answer"
    PROJECT_LIST = "project_list"
    SUMMARY = "summary"
    GROUP_SUMMARY = "group_summary"
    RECOMMENDATION = "recommendation"
    CLARIFICATION = "clarification"
    UNKNOWN = "unknown"


class SalesMetricSpec(BaseModel):
    category: str | None = None
    target: str | None = None
    aggregation: str | None = None
    timing: str | None = None


class SalesQuestionUnderstanding(BaseModel):
    response_shape: SalesQuestionResponseShape = SalesQuestionResponseShape.UNKNOWN
    metric: SalesMetricSpec = Field(default_factory=SalesMetricSpec)
    project_name_candidate: str | None = None
    requested_fields: list[str] = Field(default_factory=list)
    filters: dict[str, Any] = Field(default_factory=dict)
    temporal_scope: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = ""

    @field_validator("requested_fields", mode="before")
    @classmethod
    def normalize_requested_fields(cls, value):
        return value or []

    @field_validator("filters", "temporal_scope", mode="before")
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