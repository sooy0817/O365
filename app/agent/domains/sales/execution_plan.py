from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.agent.contracts import ClarificationOption


class SalesToolName(str, Enum):
    SUMMARY = "get_sales_summary"
    PROJECT_LOOKUP = "resolve_sales_project"
    GROUP_SUMMARY = "get_sales_group_summary"
    QUERY = "query_sales_projects"

    COLLECTION_DUE = "get_collection_due_projects"
    OVERDUE_COLLECTION = "get_overdue_collection_projects"
    UNPAID_ADVANCE = "get_unpaid_advance_projects"
    UNPAID_BALANCE = "get_unpaid_balance_projects"

    RECOMMENDATIONS = "get_sales_recommendations"
    AUTO = "auto"
    
class SalesPlanStatus(str, Enum):
    READY = "READY"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    UNSUPPORTED = "UNSUPPORTED"


class SalesExecutionIntent(str, Enum):
    SUMMARY = "summary"
    PROJECT_LIST = "project_list"
    PROJECT_LOOKUP = "project_lookup"
    RECOMMENDATION = "recommendation"
    GROUP_SUMMARY = "group_summary"


class SalesResponseMode(str, Enum):
    SUMMARY = "summary"
    LIST = "list"
    DETAIL = "detail"
    RECOMMENDATION = "recommendation"
    GROUP_SUMMARY = "group_summary"


class SalesExecutionPlan(BaseModel):
    status: SalesPlanStatus = SalesPlanStatus.READY
    tool_name: SalesToolName | None = None
    intent: SalesExecutionIntent | None = None
    response_mode: SalesResponseMode | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = Field(default="No explicit reason was provided.", min_length=1)
    response_lead: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    clarification_options: list[ClarificationOption] = Field(default_factory=list)
    allow_free_text: bool = True
    continue_previous_scope: bool = False

    @field_validator("arguments", mode="before")
    @classmethod
    def normalize_null_arguments(cls, value):
        return value or {}

    @field_validator("missing_information", "clarification_options", mode="before")
    @classmethod
    def normalize_null_lists(cls, value):
        return value or []

    @model_validator(mode="after")
    def validate_plan(self):
        if self.status == SalesPlanStatus.READY:
            if self.tool_name is None:
                raise ValueError("Ready plan requires a target tool")
            if self.intent is None or self.response_mode is None:
                raise ValueError("Ready plan requires intent and response_mode")

        if self.status == SalesPlanStatus.NEEDS_CLARIFICATION:
            if self.tool_name is None:
                self.tool_name = SalesToolName.QUERY
            if not self.clarification_question:
                self.clarification_question = "추가 정보가 필요합니다. 어떤 기준으로 조회할까요?"

        return self