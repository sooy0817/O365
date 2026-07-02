from dataclasses import dataclass
from typing import Any

from app.agent.domains.sales.execution_plan import SalesExecutionPlan


@dataclass(frozen=True)
class SalesRequirementContext:
    user_message: str
    response_shape: str | None
    tool_name: str | None
    response_mode: str | None
    metric: str | None
    current_arguments: dict[str, Any]
    slot_frame: dict[str, Any]
    intent_frame: dict[str, Any]
    temporal_scope: dict[str, Any]


def build_requirement_context(
    *,
    user_message: str,
    intent_frame: dict[str, Any],
    slot_frame: dict[str, Any],
    temporal_scope: dict[str, Any],
    decision: SalesExecutionPlan | None,
) -> SalesRequirementContext:
    current_arguments = dict(slot_frame.get("filters") or {})
    current_arguments.update(temporal_scope)

    for key in (
        "group_by",
        "group_date_field",
        "requested_fields",
        "aggregation",
        "metric",
        "date_basis",
        "collection_state",
        "top",
        "sort_direction",
    ):
        value = slot_frame.get(key)
        if value not in (None, "", []):
            current_arguments[key] = value

    project_name_candidate = slot_frame.get("project_name_candidate")
    if project_name_candidate not in (None, "", []):
        current_arguments["project_name"] = project_name_candidate

    if decision is not None:
        current_arguments.update(dict(decision.arguments or {}))

    return SalesRequirementContext(
        user_message=user_message,
        response_shape=str(intent_frame.get("response_shape") or "") or None,
        tool_name=decision.tool_name.value if decision and decision.tool_name else None,
        response_mode=decision.response_mode.value if decision and decision.response_mode else None,
        metric=str(slot_frame.get("metric") or current_arguments.get("metric") or "") or None,
        current_arguments=current_arguments,
        slot_frame=slot_frame,
        intent_frame=intent_frame,
        temporal_scope=temporal_scope,
    )
