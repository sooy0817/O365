from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AgentDomain(str, Enum):
    CALENDAR = "CALENDAR"
    TODO = "TODO"
    LISTS = "LISTS"
    SALES = "SALES"
    NOTIFICATION = "NOTIFICATION"
    DOCUMENT = "DOCUMENT"
    GENERAL = "GENERAL"


class Channel(str, Enum):
    WEB_TAB = "WEB_TAB"
    TEAMS = "TEAMS"


class RouteSource(str, Enum):
    ROUTER = "ROUTER"
    PENDING_ACTION = "PENDING_ACTION"
    ACTIVE_DOMAIN = "ACTIVE_DOMAIN"
    FALLBACK = "FALLBACK"


class ConfirmationDecision(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    UNKNOWN = "UNKNOWN"


class ConfirmationResolution(BaseModel):
    decision: ConfirmationDecision
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


class PayloadType(str, Enum):
    TEXT = "text"
    ERROR = "error"
    AUTH_REQUIRED = "auth_required"
    CLARIFICATION_REQUIRED = "clarification_required"
    SALES_SUMMARY = "sales_summary"
    SALES_PIPELINE = "sales_pipeline"
    SALES_PROJECT_LIST = "sales_project_list"
    SALES_PROJECT_DETAIL = "sales_project_detail"
    SALES_RECOMMENDATIONS = "sales_recommendations"
    SALES_COLLECTION_LIST = "sales_collection_list"
    SALES_AMOUNT_SUMMARY = "sales_amount_summary"
    SALES_RANKING = "sales_ranking"
    SALES_GROUP_SUMMARY = "sales_group_summary"
    CALENDAR_LIST = "calendar_list"
    CALENDAR_EVENT_CREATED = "calendar_event_created"
    CALENDAR_CONFLICT = "calendar_conflict"
    CALENDAR_CREATE_CONFIRM_REQUIRED = "calendar_create_confirm_required"
    TODO_LISTS = "todo_lists"
    TODO_LIST = "todo_list"
    TODO_CREATED = "todo_created"
    TODO_COMPLETED = "todo_completed"
    TODO_DELETED = "todo_deleted"
    TODO_CONFIRM_REQUIRED = "todo_confirm_required"
    NOTIFICATION_LIST = "notification_list"
    NOTIFICATION_CREATED = "notification_created"
    NOTIFICATION_DISABLED = "notification_disabled"
    NOTIFICATION_CONFIRM_REQUIRED = "notification_confirm_required"
    TEAMS_LIST = "teams_list"
    TEAM_LISTS = "team_lists"
    SITE_LISTS = "site_lists"
    LIST_ITEMS = "list_items"
    DOCUMENT_SEARCH = "document_search"
    DOCUMENT_CONTENT = "document_content"


class PendingAction(BaseModel):
    action_id: str = Field(min_length=1)
    domain: AgentDomain
    action: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    expires_at: datetime | None = None


class ClarificationOption(BaseModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    description: str | None = None
    arguments_patch: dict[str, Any] = Field(default_factory=dict)


class PendingClarification(BaseModel):
    clarification_id: str = Field(min_length=1)
    domain: AgentDomain
    original_message: str = Field(min_length=1)
    target_tool: str = Field(min_length=1)
    base_arguments: dict[str, Any] = Field(default_factory=dict)
    question: str = Field(min_length=1)
    options: list[ClarificationOption] = Field(default_factory=list)
    allow_free_text: bool = True
    clarification_type: str | None = None
    expected_slot: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    slot_metadata: dict[str, Any] = Field(default_factory=dict)
    confidence_meta: dict[str, Any] = Field(default_factory=dict)
    route_candidates: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    expires_at: datetime | None = None
    attempts: int = Field(default=0, ge=0)


class ClarificationDecision(str, Enum):
    RESOLVED = "RESOLVED"
    REASK = "REASK"
    CANCEL = "CANCEL"
    NEW_REQUEST = "NEW_REQUEST"


class ClarificationType(str, Enum):
    ROUTE_DOMAIN = "route_domain"
    EXECUTION_SLOT = "execution_slot"


class ClarificationResolution(BaseModel):
    decision: ClarificationDecision
    selected_option_id: str | None = None
    arguments_patch: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


class DomainCandidateScore(BaseModel):
    domain: AgentDomain
    router_confidence: float = Field(ge=0.0, le=1.0)
    validator_confidence: float = Field(ge=0.0, le=1.0)
    combined_confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


class RouteAssessment(BaseModel):
    selected_domain: AgentDomain | None = None
    candidates: list[DomainCandidateScore] = Field(default_factory=list)
    ambiguity_level: str = "low"
    needs_clarification: bool = False
    clarification_reason: str | None = None
    confidence_margin: float = 0.0


class AgentContext(BaseModel):
    user_id: str = Field(min_length=1)
    conversation_id: str = Field(min_length=1)
    channel: Channel
    active_domain: AgentDomain | None = None
    pending_action: PendingAction | None = None
    last_result_refs: dict[str, str] = Field(default_factory=dict)

    def routing_override(self) -> tuple[AgentDomain | None, RouteSource | None]:
        if self.pending_action is not None:
            return self.pending_action.domain, RouteSource.PENDING_ACTION
        return None, None


class RouteDecision(BaseModel):
    domain: AgentDomain
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)
    source: RouteSource = RouteSource.ROUTER
