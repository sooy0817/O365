from __future__ import annotations

from typing import Any

from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)


def compact_text(text: str) -> str:
    return "".join(str(text or "").split()).casefold()


def has_any(text: str, keywords: tuple[str, ...]) -> bool:
    normalized = compact_text(text)
    return any(compact_text(keyword) in normalized for keyword in keywords)


GROUPING_SIGNALS = (
    "담당자별",
    "담당자 기준",
    "담당자별로",
    "부서별",
    "부서 기준",
    "부서별로",
    "상태별",
    "계약상태별",
    "수금상태별",
    "검수상태별",
    "단계별",
    "사업단계별",
    "날짜별",
    "일자별",
    "고객사별",
    "발주처별",
    "기관별",
    "산하기관별",
    "묶어서",
    "묶어줘",
    "그룹",
    "집계",
    "분포",
    "통계",
)

ROW_LEVEL_SIGNALS = (
    "사업",
    "건",
    "목록",
    "리스트",
    "보여줘",
    "알려줘",
    "정리해줘",
    "뽑아줘",
    "나열",
    "것들",
)

RANKING_SIGNALS = (
    "큰순",
    "큰순서",
    "큰금액부터",
    "금액큰순",
    "금액높은순",
    "높은순",
    "많은순",
    "규모순",
    "매출규모순",
    "금액순",
    "상위",
    "top",
    "랭킹",
    "순위",
    "내림차순",
)

AMOUNT_SIGNALS = (
    "사업금액",
    "금액",
    "매출",
    "매출규모",
    "계약금액",
)


def has_grouping_signal(user_message: str, arguments: dict[str, Any] | None = None) -> bool:
    if (arguments or {}).get("group_by") not in (None, "", []):
        return True
    return has_any(user_message, GROUPING_SIGNALS)


def has_ranked_row_list_signal(
    user_message: str,
    arguments: dict[str, Any] | None = None,
) -> bool:
    arguments = arguments or {}
    if has_grouping_signal(user_message, arguments):
        return False

    has_rank_signal = (
        has_any(user_message, RANKING_SIGNALS)
        or arguments.get("sort_direction") not in (None, "", [])
        or arguments.get("top") not in (None, "", [])
    )
    if not has_rank_signal:
        return False

    return has_any(user_message, ROW_LEVEL_SIGNALS)


def is_amount_rank_request(
    user_message: str,
    arguments: dict[str, Any] | None = None,
) -> bool:
    arguments = arguments or {}
    requested_fields = set(arguments.get("requested_fields") or [])
    metric = arguments.get("metric")
    return (
        has_any(user_message, AMOUNT_SIGNALS)
        or metric == "business_amount"
        or "business_amount" in requested_fields
    )


def force_ranked_row_list_plan(
    user_message: str,
    plan: SalesExecutionPlan,
) -> SalesExecutionPlan:
    if plan.status != SalesPlanStatus.READY:
        return plan

    arguments = dict(plan.arguments or {})
    if not has_ranked_row_list_signal(user_message, arguments):
        return plan

    arguments.pop("group_by", None)
    arguments.pop("group_date_field", None)
    if is_amount_rank_request(user_message, arguments):
        requested_fields = list(dict.fromkeys(arguments.get("requested_fields") or []))
        if "business_amount" not in requested_fields:
            requested_fields.append("business_amount")
        arguments["requested_fields"] = requested_fields
        arguments.setdefault("sort_direction", "desc")

    plan.status = SalesPlanStatus.READY
    plan.tool_name = SalesToolName.QUERY
    plan.intent = SalesExecutionIntent.PROJECT_LIST
    plan.response_mode = SalesResponseMode.LIST
    plan.arguments = arguments
    plan.clarification_question = None
    plan.clarification_options = []
    plan.missing_information = []
    plan.reason = (
        "Ranked row-level project request detected; using project list sorting "
        "instead of grouped aggregation."
    )
    return plan


def force_ranked_row_list_frame(
    user_message: str,
    frame: dict[str, Any],
) -> dict[str, Any]:
    arguments = {
        **dict(frame.get("filters") or {}),
        **dict(frame.get("temporal_scope") or {}),
    }
    for key in (
        "group_by",
        "group_date_field",
        "requested_fields",
        "aggregation",
        "metric",
        "top",
        "sort_direction",
    ):
        value = frame.get(key)
        if value not in (None, "", []):
            arguments[key] = value

    if not has_ranked_row_list_signal(user_message, arguments):
        return frame

    corrected = dict(frame)
    corrected["response_shape"] = "project_list"
    corrected["intent"] = "project_list"
    corrected["response_mode"] = "list"
    corrected.pop("group_by", None)
    corrected.pop("group_date_field", None)

    if is_amount_rank_request(user_message, arguments):
        requested_fields = list(dict.fromkeys(corrected.get("requested_fields") or []))
        if "business_amount" not in requested_fields:
            requested_fields.append("business_amount")
        corrected["requested_fields"] = requested_fields
        corrected.setdefault("sort_direction", "desc")

    corrected["correction_reason"] = (
        "ranked_row_list_request_overrode_group_summary"
    )
    return corrected
