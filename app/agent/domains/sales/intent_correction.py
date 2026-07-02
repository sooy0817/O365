from __future__ import annotations

from typing import Any

from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)


EMPTY_VALUES = (None, "", [])


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value or {}) if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    if value in EMPTY_VALUES:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _has_value(value: Any) -> bool:
    return value not in EMPTY_VALUES


def _has_any_key(frame: dict[str, Any], keys: tuple[str, ...]) -> bool:
    return any(_has_value(frame.get(key)) for key in keys)


def _semantic_parts(frame: dict[str, Any]) -> dict[str, dict[str, Any]]:
    grouping_frame = _as_dict(frame.get("grouping_frame") or frame.get("grouping"))
    aggregation_frame = _as_dict(
        frame.get("aggregation_frame") or frame.get("aggregation")
    )
    ordering_frame = _as_dict(frame.get("ordering_frame") or frame.get("ordering"))
    ranking_frame = _as_dict(frame.get("ranking_frame") or frame.get("ranking"))
    subject_frame = _as_dict(frame.get("subject_frame") or frame.get("subject"))
    operation_frame = _as_dict(frame.get("operation_frame") or frame.get("operation"))
    event_frame = _as_dict(frame.get("event_frame") or frame.get("event"))

    return {
        "grouping": grouping_frame,
        "aggregation": aggregation_frame,
        "ordering": ordering_frame,
        "ranking": ranking_frame,
        "subject": subject_frame,
        "operation": operation_frame,
        "event": event_frame,
    }


def _grouping_requested(frame: dict[str, Any]) -> bool:
    parts = _semantic_parts(frame)
    grouping_frame = parts["grouping"]
    aggregation_frame = parts["aggregation"]

    if _has_any_key(grouping_frame, ("field", "fields", "dimension", "dimensions", "by")):
        return True
    if _has_any_key(aggregation_frame, ("function", "metric", "metrics", "measure")):
        return True
    if _has_value(frame.get("group_by")) or _has_value(frame.get("group_date_field")):
        return True

    aggregation = frame.get("aggregation")
    if isinstance(aggregation, str) and aggregation.strip():
        return True
    metric = frame.get("metric")
    return _has_value(metric) and frame.get("response_mode") in {
        "summary",
        "group_summary",
    }


def _row_collection_requested(frame: dict[str, Any]) -> bool:
    parts = _semantic_parts(frame)
    subject_frame = parts["subject"]
    operation_frame = parts["operation"]
    ordering_frame = parts["ordering"]
    ranking_frame = parts["ranking"]
    event_frame = parts["event"]

    granularity = str(subject_frame.get("granularity") or "").strip().casefold()
    operation_type = str(operation_frame.get("type") or "").strip().casefold()
    entity = str(subject_frame.get("entity") or "").strip().casefold()

    if granularity in {"row", "record", "item", "project"}:
        return True
    if operation_type in {"list", "rank", "sort", "filter"}:
        return True
    if entity in {"project", "projects"} and not _grouping_requested(frame):
        return True
    if _has_any_key(ordering_frame, ("field", "fields", "direction", "order")):
        return not _grouping_requested(frame)
    if _has_any_key(ranking_frame, ("sort_field", "rank_field", "sort_direction", "top")):
        return not _grouping_requested(frame)
    if _has_any_key(frame, ("sort_field", "sort_direction", "top")):
        return not _grouping_requested(frame)
    return _has_any_key(event_frame, ("event_type", "date_basis")) and not _grouping_requested(frame)


def _ordering_values(frame: dict[str, Any]) -> dict[str, Any]:
    parts = _semantic_parts(frame)
    ordering_frame = parts["ordering"]
    ranking_frame = parts["ranking"]

    sort_field = (
        ordering_frame.get("field")
        or ordering_frame.get("sort_field")
        or ranking_frame.get("sort_field")
        or ranking_frame.get("rank_field")
        or frame.get("sort_field")
    )
    sort_direction = (
        ordering_frame.get("direction")
        or ordering_frame.get("sort_direction")
        or ranking_frame.get("sort_direction")
        or frame.get("sort_direction")
    )
    top = ordering_frame.get("top") or ranking_frame.get("top") or frame.get("top")

    values: dict[str, Any] = {}
    if _has_value(sort_field):
        values["sort_field"] = sort_field
    if _has_value(sort_direction):
        values["sort_direction"] = sort_direction
    if _has_value(top):
        values["top"] = top
    return values


def _requested_fields_from_semantics(frame: dict[str, Any]) -> list[str]:
    requested_fields = list(dict.fromkeys(_as_list(frame.get("requested_fields"))))
    sort_field = _ordering_values(frame).get("sort_field")
    if _has_value(sort_field) and sort_field not in requested_fields:
        requested_fields.append(str(sort_field))
    return requested_fields


def has_grouping_signal(
    user_message: str,
    arguments: dict[str, Any] | None = None,
) -> bool:
    del user_message
    return _grouping_requested(arguments or {})


def has_ranked_row_list_signal(
    user_message: str,
    arguments: dict[str, Any] | None = None,
) -> bool:
    del user_message
    arguments = arguments or {}
    return _row_collection_requested(arguments) and bool(_ordering_values(arguments))


def is_amount_rank_request(
    user_message: str,
    arguments: dict[str, Any] | None = None,
) -> bool:
    del user_message
    return _ordering_values(arguments or {}).get("sort_field") == "business_amount"


def force_ranked_row_list_plan(
    user_message: str,
    plan: SalesExecutionPlan,
) -> SalesExecutionPlan:
    del user_message
    if plan.status != SalesPlanStatus.READY:
        return plan

    arguments = dict(plan.arguments or {})
    if not _row_collection_requested(arguments) or _grouping_requested(arguments):
        return plan

    ordering_values = _ordering_values(arguments)
    if not ordering_values and plan.tool_name != SalesToolName.GROUP_SUMMARY:
        return plan

    arguments.pop("group_by", None)
    arguments.pop("group_date_field", None)
    arguments.update(ordering_values)

    requested_fields = _requested_fields_from_semantics(arguments)
    if requested_fields:
        arguments["requested_fields"] = requested_fields

    plan.status = SalesPlanStatus.READY
    plan.tool_name = SalesToolName.QUERY
    plan.intent = SalesExecutionIntent.PROJECT_LIST
    plan.response_mode = SalesResponseMode.LIST
    plan.arguments = arguments
    plan.clarification_question = None
    plan.clarification_options = []
    plan.missing_information = []
    plan.reason = (
        "Semantic frame describes row-level projects with ordering and no "
        "grouping/aggregation; using project list execution."
    )
    return plan


def force_ranked_row_list_frame(
    user_message: str,
    frame: dict[str, Any],
) -> dict[str, Any]:
    del user_message
    if not _row_collection_requested(frame) or _grouping_requested(frame):
        return frame

    ordering_values = _ordering_values(frame)
    if not ordering_values and frame.get("response_mode") != "group_summary":
        return frame

    corrected = dict(frame)
    corrected["response_shape"] = "project_list"
    corrected["intent"] = "project_list"
    corrected["response_mode"] = "list"
    corrected.pop("group_by", None)
    corrected.pop("group_date_field", None)
    corrected.update(ordering_values)

    requested_fields = _requested_fields_from_semantics(corrected)
    if requested_fields:
        corrected["requested_fields"] = requested_fields

    corrected["correction_reason"] = "semantic_frame_row_list_consistency"
    return corrected
