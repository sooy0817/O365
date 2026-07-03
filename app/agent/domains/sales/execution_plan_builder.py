from __future__ import annotations

from typing import Any, Callable

from app.agent.contracts import ClarificationOption
from app.agent.domains.sales.capability_registry import SUMMARY_COMPOSABLE_METRICS
from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)
from app.agent.domains.sales.sales_semantics import (
    CanonicalResponseShape,
    normalize_response_shape,
)
from app.agent.domains.sales.slot_aliases import (
    REQUESTED_FIELD_VALUES,
    normalize_requested_fields,
)


def has_executable_amount_summary(arguments: dict[str, Any]) -> bool:
    metric = str(arguments.get("metric") or "").strip()
    aggregation = str(arguments.get("aggregation") or "").strip().casefold()
    if aggregation not in {"sum", "total", "count", "avg", "average"}:
        return False
    if metric in SUMMARY_COMPOSABLE_METRICS:
        return True
    return metric.endswith("_amount")


def build_execution_plan_from_semantic_frame(
    frame: dict[str, Any],
    *,
    execution_date_fields: set[str],
    mentions_basis_or_metric_gap: Callable[[list[Any]], bool],
    is_current_snapshot_summary_amount_metric_frame: Callable[[dict[str, Any]], bool],
) -> SalesExecutionPlan | None:
    intent = frame.get("intent")
    normalized_shape = normalize_response_shape(
        intent=intent,
        response_shape=frame.get("response_shape"),
        response_mode=frame.get("response_mode"),
    )
    filters = dict(frame.get("filters") or {})
    temporal_scope = dict(frame.get("temporal_scope") or {})
    date_basis_resolution = dict(frame.get("date_basis_resolution") or {})
    capability_review = dict(frame.get("capability_review") or {})

    arguments = {
        **filters,
        **temporal_scope,
    }
    date_basis = frame.get("date_basis")
    if date_basis not in (None, "", []):
        arguments["date_basis"] = date_basis

    for key in (
        "requested_fields",
        "aggregation",
        "metric",
        "top",
        "sort_field",
        "sort_direction",
    ):
        value = frame.get(key)
        if value not in (None, "", []):
            arguments[key] = value

    resolved_date_field = date_basis_resolution.get("resolved_date_field")
    if resolved_date_field not in (None, "", []):
        arguments["date_field"] = resolved_date_field
    elif date_basis not in (None, "", []) and date_basis in execution_date_fields:
        arguments["date_field"] = date_basis
    else:
        arguments.pop("date_field", None)

    if date_basis_resolution.get("resolution_mode") == "tool_route":
        arguments.pop("date_field", None)

    confidence = max(float(frame.get("confidence") or 0.0), 0.8)
    capability_status = capability_review.get("status")
    has_complete_snapshot_metric = is_current_snapshot_summary_amount_metric_frame(frame)
    if capability_status == "needs_clarification":
        if has_complete_snapshot_metric and mentions_basis_or_metric_gap(
            list(capability_review.get("missing_information") or [])
            + [capability_review.get("reason")]
        ):
            capability_status = "single"
        else:
            return SalesExecutionPlan(
                status=SalesPlanStatus.NEEDS_CLARIFICATION,
                tool_name=SalesToolName.QUERY,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments=arguments,
                confidence=max(float(capability_review.get("confidence") or confidence), 0.0),
                reason=str(
                    capability_review.get("reason")
                    or frame.get("reason")
                    or "Additional information is required."
                ),
                missing_information=list(capability_review.get("missing_information") or []),
                clarification_question=capability_review.get("clarification_question")
                or frame.get("clarification_question")
                or "추가 정보가 필요합니다.",
                allow_free_text=True,
            )

    if capability_status == "unsupported":
        return SalesExecutionPlan(
            status=SalesPlanStatus.UNSUPPORTED,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments=arguments,
            confidence=max(float(capability_review.get("confidence") or confidence), 0.0),
            reason=str(
                capability_review.get("reason")
                or frame.get("reason")
                or "This sales request is not supported by the current capabilities."
            ),
        )
    reason = frame.get("reason") or "Semantic planner result mapped to an execution plan."

    if capability_review.get("strategy") == "summary_payload_compose":
        return SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments=arguments,
            confidence=max(float(capability_review.get("confidence") or confidence), confidence),
            reason=str(capability_review.get("reason") or reason),
            continue_previous_scope=bool(frame.get("continue_previous_scope")),
        )

    if (
        normalized_shape in (None, CanonicalResponseShape.UNKNOWN)
        and has_executable_amount_summary(arguments)
        and not date_basis_resolution.get("needs_user_input")
    ):
        return SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments=arguments,
            confidence=confidence,
            reason=(
                frame.get("reason")
                or "Amount aggregation slots are complete, so the request can be executed as a summary."
            ),
            continue_previous_scope=bool(frame.get("continue_previous_scope")),
        )

    recovered_snapshot_metric = False
    if (
        (intent == "clarification" or frame.get("ambiguities"))
        and has_complete_snapshot_metric
        and mentions_basis_or_metric_gap(
            list(frame.get("ambiguities") or [])
            + [frame.get("clarification_question"), frame.get("critique_reason")]
        )
    ):
        normalized_shape = CanonicalResponseShape.SUMMARY
        recovered_snapshot_metric = True

    if intent == "clarification" or (frame.get("ambiguities") and not recovered_snapshot_metric):
        clarification_options = []
        for option in frame.get("clarification_options") or []:
            try:
                clarification_options.append(ClarificationOption.model_validate(option))
            except Exception:
                continue

        return SalesExecutionPlan(
            status=SalesPlanStatus.NEEDS_CLARIFICATION,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments=arguments,
            confidence=confidence,
            reason=reason,
            missing_information=list(frame.get("ambiguities") or []),
            clarification_question=(
                frame.get("clarification_question")
                or "조회 기준을 조금 더 확인해야 합니다."
            ),
            clarification_options=clarification_options,
            allow_free_text=True,
        )

    if intent == "project_field":
        project_name = str(frame.get("project_name_candidate") or "").strip()
        requested_fields = [
            field
            for field in normalize_requested_fields(list(frame.get("requested_fields") or []))
            if field in REQUESTED_FIELD_VALUES
        ]
        requested_fields_confidence = frame.get("requested_fields_confidence")
        if not project_name or not requested_fields:
            return SalesExecutionPlan(
                status=SalesPlanStatus.NEEDS_CLARIFICATION,
                tool_name=SalesToolName.PROJECT_LOOKUP,
                intent=SalesExecutionIntent.PROJECT_LOOKUP,
                response_mode=SalesResponseMode.DETAIL,
                arguments=arguments,
                confidence=confidence,
                reason="Project name or requested fields are incomplete.",
                missing_information=["project_name", "requested_fields"],
                clarification_question="어떤 사업의 어떤 정보를 보고 싶은지 알려주세요.",
            )

        if requested_fields_confidence is not None and float(requested_fields_confidence) < 0.75:
            return SalesExecutionPlan(
                status=SalesPlanStatus.NEEDS_CLARIFICATION,
                tool_name=SalesToolName.PROJECT_LOOKUP,
                intent=SalesExecutionIntent.PROJECT_LOOKUP,
                response_mode=SalesResponseMode.DETAIL,
                arguments={"project_name": project_name},
                confidence=max(min(float(requested_fields_confidence), 1.0), 0.0),
                reason="Requested field parsing confidence is too low for direct execution.",
                missing_information=["requested_fields"],
                clarification_question="어떤 정보를 자세히 보고 싶은지 알려주세요.",
            )

        return SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.PROJECT_LOOKUP,
            intent=SalesExecutionIntent.PROJECT_LOOKUP,
            response_mode=SalesResponseMode.DETAIL,
            arguments={
                "project_name": project_name,
                "requested_fields": requested_fields,
                "candidate_limit": 5,
            },
            confidence=confidence,
            reason=reason,
        )

    if normalized_shape == CanonicalResponseShape.LIST:
        preferred_tool = date_basis_resolution.get("preferred_tool")
        if preferred_tool == SalesToolName.COLLECTION_DUE.value:
            return SalesExecutionPlan(
                status=SalesPlanStatus.READY,
                tool_name=SalesToolName.COLLECTION_DUE,
                intent=SalesExecutionIntent.PROJECT_LIST,
                response_mode=SalesResponseMode.LIST,
                arguments=arguments,
                confidence=confidence,
                reason=reason,
                continue_previous_scope=bool(frame.get("continue_previous_scope")),
            )
        return SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.QUERY,
            intent=SalesExecutionIntent.PROJECT_LIST,
            response_mode=SalesResponseMode.LIST,
            arguments=arguments,
            confidence=confidence,
            reason=reason,
            continue_previous_scope=bool(frame.get("continue_previous_scope")),
        )

    if normalized_shape == CanonicalResponseShape.SUMMARY:
        return SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.SUMMARY,
            intent=SalesExecutionIntent.SUMMARY,
            response_mode=SalesResponseMode.SUMMARY,
            arguments=arguments,
            confidence=confidence,
            reason=reason,
            continue_previous_scope=bool(frame.get("continue_previous_scope")),
        )

    if normalized_shape == CanonicalResponseShape.GROUPED:
        group_by = frame.get("group_by")
        group_date_field = frame.get("group_date_field")
        if group_by:
            arguments["group_by"] = group_by
        if group_date_field:
            arguments["group_date_field"] = group_date_field

        return SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.GROUP_SUMMARY,
            intent=SalesExecutionIntent.GROUP_SUMMARY,
            response_mode=SalesResponseMode.GROUP_SUMMARY,
            arguments=arguments,
            confidence=confidence,
            reason=reason,
            continue_previous_scope=bool(frame.get("continue_previous_scope")),
        )

    if normalized_shape == CanonicalResponseShape.RECOMMENDATION or intent == "recommendation":
        return SalesExecutionPlan(
            status=SalesPlanStatus.READY,
            tool_name=SalesToolName.RECOMMENDATIONS,
            intent=SalesExecutionIntent.RECOMMENDATION,
            response_mode=SalesResponseMode.RECOMMENDATION,
            arguments=arguments,
            confidence=confidence,
            reason=reason,
        )

    return None
