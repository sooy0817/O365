from typing import Any

from app.agent.domains.sales.slot_aliases import (
    REQUESTED_FIELD_ALIASES,
    infer_date_basis_from_text,
    normalize_requested_field,
)


def _normalize(text: str) -> str:
    return "".join(str(text or "").split()).casefold()


def resolve_temporal_slot(
    *,
    user_message: str,
    slot_definition: Any,
    planning_context: dict[str, Any],
    base_arguments: dict[str, Any],
) -> dict[str, Any]:
    normalized = _normalize(user_message)
    temporal_aliases = {
        "\uc624\ub298": {"period": "today"},
        "\ud604\uc7ac": {"period": "today"},
        "\uc9c0\uae08": {"period": "today"},
        "\uc774\ubc88\uc8fc": {"period": "this_week"},
        "\uc774\ubc88\uc8fc\uac04": {"period": "this_week"},
        "\ub0b4\uc77c": {"period": "tomorrow"},
        "\ub2e4\uc74c\uc8fc": {"period": "next_week"},
        "\uc774\ubc88\ub2ec": {"period": "this_month"},
        "\ub2e4\uc74c\ub2ec": {"period": "next_month"},
        "\uc9c0\ub09c\ub2ec": {"period": "last_month"},
        "\uc774\ubc88\ubd84\uae30": {"period": "this_quarter"},
        "\ub2e4\uc74c\ubd84\uae30": {"period": "next_quarter"},
        "\uc800\ubc88\ubd84\uae30": {"period": "last_quarter"},
        "\uc9c0\ub09c\ubd84\uae30": {"period": "last_quarter"},
        "\uc62c\ud574": {"period": "this_year"},
        "\ub0b4\ub144": {"period": "next_year"},
        "\uc791\ub144": {"period": "last_year"},
    }
    for alias, patch in temporal_aliases.items():
        if alias in normalized:
            return patch
    return {}


def resolve_collection_timing_slot(
    *,
    user_message: str,
    slot_definition: Any,
    planning_context: dict[str, Any],
    base_arguments: dict[str, Any],
) -> dict[str, Any]:
    normalized = _normalize(user_message)
    if any(
        token in normalized
        for token in (
            "\ubbf8\uc218\uae08",
            "\ubabb\ubc1b",
            "\uc548\ubc1b",
            "\ubbf8\uc785\uae08",
        )
    ):
        return {"collection_state": "unpaid"}
    if any(
        token in normalized
        for token in (
            "\uc5f0\uccb4",
            "\uae30\ud55c\uc9c0\ub09c",
            "\uc9c0\ub0ac\ub294\ub370\ubabb\ubc1b",
        )
    ):
        return {"collection_state": "overdue"}
    if any(
        token in normalized
        for token in (
            "\uc2e4\uc81c\uc218\uae08",
            "\uc218\uae08\uc644\ub8cc",
            "\uc785\uae08\ub41c",
            "\ubc1b\uc740\uae08\uc561",
        )
    ):
        return {"collection_state": "collected"}
    if any(
        token in normalized
        for token in (
            "\uc608\uc815\uc218\uae08",
            "\ubc1b\uc744\uc608\uc815",
            "\uc785\uae08\uc608\uc815",
        )
    ):
        return {"collection_state": "due"}
    return {}


def resolve_group_by_slot(
    *,
    user_message: str,
    slot_definition: Any,
    planning_context: dict[str, Any],
    base_arguments: dict[str, Any],
) -> dict[str, Any]:
    normalized = _normalize(user_message)
    aliases = {
        "\ub2f4\ub2f9\uc790": "owner_name",
        "\ub2f4\ub2f9\uc790\ubcc4": "owner_name",
        "\ubd80\uc11c": "department",
        "\ubd80\uc11c\ubcc4": "department",
        "\uacc4\uc57d\uc0c1\ud0dc": "contract_status",
        "\uacc4\uc57d\uc0c1\ud0dc\ubcc4": "contract_status",
        "\uc218\uae08\uc0c1\ud0dc": "collection_status",
        "\uc218\uae08\uc0c1\ud0dc\ubcc4": "collection_status",
        "\ub0a0\uc9dc": "date",
        "\ub0a0\uc9dc\ubcc4": "date",
    }
    for alias, group_by in aliases.items():
        if alias in normalized:
            return {"group_by": group_by}
    return {}


def resolve_group_date_field_slot(
    *,
    user_message: str,
    slot_definition: Any,
    planning_context: dict[str, Any],
    base_arguments: dict[str, Any],
) -> dict[str, Any]:
    field = infer_date_basis_from_text(user_message)
    if field == "collection_due":
        return {"group_date_field": "balance_due_date"}
    if field:
        return {"group_date_field": field}
    return {}


def resolve_project_identifier_slot(
    *,
    user_message: str,
    slot_definition: Any,
    planning_context: dict[str, Any],
    base_arguments: dict[str, Any],
) -> dict[str, Any]:
    text = str(user_message or "").strip()
    if not text:
        return {}
    if text.upper().startswith("PRJ-"):
        return {"project_id": text}
    return {"project_name": text}


def resolve_requested_fields_slot(
    *,
    user_message: str,
    slot_definition: Any,
    planning_context: dict[str, Any],
    base_arguments: dict[str, Any],
) -> dict[str, Any]:
    normalized = _normalize(user_message)
    resolved: list[str] = []
    for item in REQUESTED_FIELD_ALIASES:
        if any(
            _normalize(alias) in normalized
            for alias in (item.field, item.label, *item.aliases)
        ):
            normalized_field = normalize_requested_field(item.field)
            if normalized_field not in resolved:
                resolved.append(normalized_field)
    return {"requested_fields": resolved} if resolved else {}


def resolve_list_scope_slot(
    *,
    user_message: str,
    slot_definition: Any,
    planning_context: dict[str, Any],
    base_arguments: dict[str, Any],
) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    patch.update(
        resolve_temporal_slot(
            user_message=user_message,
            slot_definition=slot_definition,
            planning_context=planning_context,
            base_arguments=base_arguments,
        )
    )
    patch.update(
        resolve_collection_timing_slot(
            user_message=user_message,
            slot_definition=slot_definition,
            planning_context=planning_context,
            base_arguments=base_arguments,
        )
    )
    return patch


SLOT_RESOLVER_REGISTRY = {
    "temporal": resolve_temporal_slot,
    "collection_timing": resolve_collection_timing_slot,
    "group_by": resolve_group_by_slot,
    "group_date_field": resolve_group_date_field_slot,
    "project_identifier": resolve_project_identifier_slot,
    "requested_fields": resolve_requested_fields_slot,
    "list_scope": resolve_list_scope_slot,
}
