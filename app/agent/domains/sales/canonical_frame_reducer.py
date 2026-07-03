from __future__ import annotations

from typing import Any, Callable

from app.agent.domains.sales.sales_semantic_linker import (
    SemanticLinkResult,
    link_canonical_sales_semantics,
)
from app.agent.domains.sales.sales_semantic_policy import (
    amount_metric_for_installment,
    collection_filters_for_state,
)
from app.agent.domains.sales.sales_semantics import (
    CanonicalResponseShape,
    is_overdue_state,
    normalize_response_shape,
)


def build_canonical_sales_frame(
    *,
    intent_frame: dict[str, Any],
    slot_frame: dict[str, Any],
    project_reference_frame: dict[str, Any],
    temporal_frame: dict[str, Any],
    date_basis_resolution: dict[str, Any],
    capability_review: dict[str, Any],
    planner_critique: dict[str, Any],
    relation_hypotheses: list[dict[str, Any]],
    replan_attempts: int,
    planning_context: dict[str, Any],
    user_message: str,
    today_iso: str,
    has_executable_amount_summary: Callable[[dict[str, Any]], bool],
    only_recoverable_ambiguities: Callable[[Any], bool],
) -> dict[str, Any]:
    filters = dict(slot_frame.get("filters") or {})
    temporal_scope = dict(
        (temporal_frame or {}).get("temporal_scope")
        or slot_frame.get("temporal_scope")
        or {}
    )
    semantic_link = link_canonical_sales_semantics(
        intent_frame=intent_frame,
        slot_frame=slot_frame,
        date_basis_resolution=date_basis_resolution,
    )
    semantic_slots = dict(semantic_link.resolved)
    semantic_candidates = dict(semantic_link.candidates)

    collection_filters = collection_filters_for_state(
        semantic_slots.get("collection_state")
    )
    filters.update(
        {
            key: value
            for key, value in collection_filters.items()
            if key not in filters or filters.get(key) in (None, "", [])
        }
    )

    installment_type = semantic_slots.get("installment_type")
    if installment_type and filters.get("installment_type") in (None, "", []):
        filters["installment_type"] = installment_type

    frame = {
        **intent_frame,
        **slot_frame,
        "filters": filters,
        "temporal_scope": temporal_scope,
        "project_reference": dict(project_reference_frame or {}),
        "date_basis_resolution": dict(date_basis_resolution or {}),
        "capability_review": dict(capability_review or {}),
        "planner_critique": dict(planner_critique or {}),
        "relation_hypotheses": list(relation_hypotheses or []),
        "replan_attempts": replan_attempts,
        "semantic_slots": semantic_slots,
        "semantic_candidates": semantic_candidates,
        "semantic_evidence_fields": list(semantic_link.evidence_fields),
        "source_frames": {
            "intent_frame": dict(intent_frame or {}),
            "slot_frame": dict(slot_frame or {}),
            "temporal_frame": dict(temporal_frame or {}),
        },
    }

    if installment_type:
        if frame.get("metric") in (None, "", [], "collection_amount"):
            amount_metric = amount_metric_for_installment(installment_type)
            if amount_metric:
                frame["metric"] = amount_metric
        if frame.get("aggregation") in (None, "", []):
            frame["aggregation"] = "sum"

    aggregation_frame = dict(frame.get("aggregation_frame") or {})
    metric = (
        frame.get("metric")
        or aggregation_frame.get("metric")
        or aggregation_frame.get("measure")
    )
    aggregation = (
        frame.get("aggregation")
        or aggregation_frame.get("function")
        or aggregation_frame.get("aggregation")
    )
    if metric not in (None, "", []):
        frame["metric"] = metric
    if aggregation not in (None, "", []):
        frame["aggregation"] = aggregation

    has_date_basis = any(
        value not in (None, "", [])
        for value in (
            frame.get("date_basis"),
            date_basis_resolution.get("resolved_date_field"),
            date_basis_resolution.get("preferred_tool"),
            semantic_slots.get("date_field"),
        )
    )
    if (
        is_overdue_state(semantic_slots.get("collection_state"))
        and filters.get("uncollected_only") is True
        and has_date_basis
        and not any(
            temporal_scope.get(key) not in (None, "", [], False)
            for key in ("date_from", "date_to", "period", "within_days", "all_time")
        )
    ):
        temporal_scope["date_to"] = today_iso
        temporal_scope["period_label"] = f"~{today_iso}"
        temporal_scope["inferred_from_collection_state"] = "overdue"

    executable_arguments = {
        **filters,
        **temporal_scope,
        "metric": frame.get("metric"),
        "aggregation": frame.get("aggregation"),
        "date_basis": frame.get("date_basis"),
    }
    resolved_date_field = (
        date_basis_resolution.get("resolved_date_field")
        or semantic_slots.get("date_field")
    )
    if resolved_date_field not in (None, "", []):
        executable_arguments["date_field"] = resolved_date_field

    previous_query_context = dict((planning_context or {}).get("previous_query_context") or {})
    has_new_scope = bool(filters) or any(
        temporal_scope.get(key) not in (None, "", [], False)
        for key in ("date_from", "date_to", "period", "within_days", "all_time")
    )
    has_new_project_target = any(
        frame.get(key) not in (None, "", [])
        for key in ("project_name_candidate", "project_id", "project_name")
    )
    has_new_field_request = bool(frame.get("requested_fields"))
    has_new_grouping = any(
        frame.get(key) not in (None, "", [])
        for key in ("group_by", "group_date_field")
    )
    has_new_aggregation = any(
        frame.get(key) not in (None, "", [])
        for key in ("metric", "aggregation")
    )
    response_shape = normalize_response_shape(
        intent=frame.get("intent"),
        response_shape=frame.get("response_shape"),
        response_mode=frame.get("response_mode"),
    )
    is_underspecified_followup = (
        previous_query_context
        and not has_new_scope
        and not has_new_project_target
        and not has_new_field_request
        and not has_new_grouping
        and not has_new_aggregation
        and response_shape in (None, CanonicalResponseShape.UNKNOWN)
    )
    if (
        frame.get("continue_previous_scope") is not True
        and is_underspecified_followup
    ):
        frame["continue_previous_scope"] = True

    if (
        frame.get("continue_previous_scope") is True
        and previous_query_context
        and response_shape
        in (None, CanonicalResponseShape.UNKNOWN, CanonicalResponseShape.LIST)
        and not has_new_project_target
        and not has_new_field_request
        and not has_new_grouping
        and not has_new_aggregation
    ):
        frame["intent"] = "project_list"
        frame["response_shape"] = "project_list"
        frame["response_mode"] = "list"
        frame["semantic_recovered"] = True
        frame["semantic_recovery_reason"] = (
            "Follow-up request inherits the previous sales scope and asks for matching projects."
        )
        if only_recoverable_ambiguities(frame.get("ambiguities")):
            frame["ambiguities"] = []

    if (
        has_executable_amount_summary(executable_arguments)
        and date_basis_resolution.get("needs_user_input") is not True
    ):
        frame["intent"] = "summary"
        frame["response_shape"] = "summary"
        frame["response_mode"] = "summary"
        frame["semantic_recovered"] = True
        frame["semantic_recovery_reason"] = (
            "Complete amount aggregation slots determine a summary answer."
        )
        if only_recoverable_ambiguities(frame.get("ambiguities")):
            frame["ambiguities"] = []

    frame["temporal_scope"] = temporal_scope
    frame["executable_arguments"] = {
        key: value
        for key, value in executable_arguments.items()
        if value not in (None, "", [])
    }
    return frame
