from __future__ import annotations

from enum import Enum


class InstallmentType(str, Enum):
    ADVANCE = "advance"
    INTERIM = "interim"
    BALANCE = "balance"
    UNKNOWN = "unknown"


class DateRole(str, Enum):
    DUE = "due"
    COLLECTED = "collected"
    ISSUE = "issue"
    UNKNOWN = "unknown"


class CollectionState(str, Enum):
    DUE = "due"
    UNCOLLECTED = "uncollected"
    OVERDUE = "overdue"
    COLLECTED = "collected"
    UNKNOWN = "unknown"


class CanonicalResponseShape(str, Enum):
    SUMMARY = "summary"
    LIST = "list"
    DETAIL = "detail"
    GROUPED = "grouped"
    RECOMMENDATION = "recommendation"
    UNKNOWN = "unknown"


def normalize_installment_type(value: object) -> InstallmentType | None:
    normalized = str(value or "").strip().casefold()
    if not normalized:
        return None
    mapping = {
        InstallmentType.ADVANCE.value: InstallmentType.ADVANCE,
        InstallmentType.INTERIM.value: InstallmentType.INTERIM,
        InstallmentType.BALANCE.value: InstallmentType.BALANCE,
        InstallmentType.UNKNOWN.value: InstallmentType.UNKNOWN,
    }
    return mapping.get(normalized)


def normalize_date_role(value: object) -> DateRole | None:
    normalized = str(value or "").strip().casefold()
    if not normalized:
        return None
    mapping = {
        DateRole.DUE.value: DateRole.DUE,
        DateRole.COLLECTED.value: DateRole.COLLECTED,
        DateRole.ISSUE.value: DateRole.ISSUE,
        DateRole.UNKNOWN.value: DateRole.UNKNOWN,
    }
    return mapping.get(normalized)


def normalize_collection_state(value: object) -> CollectionState | None:
    normalized = str(value or "").strip().casefold()
    if not normalized:
        return None
    mapping = {
        "due": CollectionState.DUE,
        "uncollected": CollectionState.UNCOLLECTED,
        "unpaid": CollectionState.UNCOLLECTED,
        "overdue": CollectionState.OVERDUE,
        "collected": CollectionState.COLLECTED,
        "unknown": CollectionState.UNKNOWN,
    }
    return mapping.get(normalized)


def normalize_response_shape(
    *,
    intent: object = None,
    response_shape: object = None,
    response_mode: object = None,
) -> CanonicalResponseShape | None:
    values = [intent, response_shape, response_mode]
    mapping = {
        "summary": CanonicalResponseShape.SUMMARY,
        "project_list": CanonicalResponseShape.LIST,
        "list": CanonicalResponseShape.LIST,
        "project_field": CanonicalResponseShape.DETAIL,
        "project_lookup": CanonicalResponseShape.DETAIL,
        "detail": CanonicalResponseShape.DETAIL,
        "group_summary": CanonicalResponseShape.GROUPED,
        "grouped": CanonicalResponseShape.GROUPED,
        "recommendation": CanonicalResponseShape.RECOMMENDATION,
        "unknown": CanonicalResponseShape.UNKNOWN,
        "clarification": CanonicalResponseShape.UNKNOWN,
    }
    for value in values:
        normalized = str(value or "").strip().casefold()
        if not normalized:
            continue
        matched = mapping.get(normalized)
        if matched is not None:
            return matched
    return None


def is_uncollected_state(value: object) -> bool:
    state = normalize_collection_state(value)
    return state in {CollectionState.UNCOLLECTED, CollectionState.OVERDUE}


def is_overdue_state(value: object) -> bool:
    return normalize_collection_state(value) == CollectionState.OVERDUE


def response_shape_value(value: object) -> str | None:
    normalized = normalize_response_shape(response_shape=value)
    return normalized.value if normalized is not None else None
