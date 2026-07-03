from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agent.domains.sales.sales_semantic_policy import (
    evidence_fields_for_installment,
    resolve_date_field_binding,
)
from app.agent.domains.sales.sales_semantics import (
    normalize_collection_state,
    normalize_installment_type,
    normalize_response_shape,
)


@dataclass
class SemanticLinkResult:
    candidates: dict[str, list[str]] = field(default_factory=dict)
    resolved: dict[str, str] = field(default_factory=dict)
    evidence_fields: list[str] = field(default_factory=list)

    def model_dump(self) -> dict[str, Any]:
        return {
            "candidates": dict(self.candidates),
            "resolved": dict(self.resolved),
            "evidence_fields": list(self.evidence_fields),
        }


def link_canonical_sales_semantics(
    *,
    intent_frame: dict[str, Any],
    slot_frame: dict[str, Any],
    date_basis_resolution: dict[str, Any],
) -> SemanticLinkResult:
    filters = dict(slot_frame.get("filters") or {})
    temporal_scope = dict(slot_frame.get("temporal_scope") or {})

    result = SemanticLinkResult()

    raw_date_field = (
        date_basis_resolution.get("resolved_date_field")
        or temporal_scope.get("date_field")
        or slot_frame.get("date_basis")
        or intent_frame.get("date_basis")
    )
    raw_installment_type = filters.get("installment_type")
    raw_collection_state = slot_frame.get("collection_state")
    raw_shape = normalize_response_shape(
        intent=intent_frame.get("intent"),
        response_shape=intent_frame.get("response_shape"),
        response_mode=intent_frame.get("response_mode") or intent_frame.get("answer_mode"),
    )

    installment_type = normalize_installment_type(raw_installment_type)
    if installment_type is not None:
        result.candidates["installment_type"] = [installment_type.value]
        result.resolved["installment_type"] = installment_type.value

    if raw_date_field not in (None, "", []):
        result.candidates["date_field"] = [str(raw_date_field)]
        result.resolved["date_field"] = str(raw_date_field)
        derived_installment_type, derived_date_role = resolve_date_field_binding(raw_date_field)
        if derived_installment_type is not None:
            result.candidates.setdefault(
                "installment_type",
                [derived_installment_type.value],
            )
            result.resolved.setdefault(
                "installment_type",
                derived_installment_type.value,
            )
        if derived_date_role is not None:
            result.candidates["date_role"] = [derived_date_role.value]
            result.resolved["date_role"] = derived_date_role.value

    collection_state = normalize_collection_state(raw_collection_state)
    if collection_state is not None:
        result.candidates["collection_state"] = [collection_state.value]
        result.resolved["collection_state"] = collection_state.value

    if raw_shape is not None:
        result.candidates["response_shape"] = [raw_shape.value]
        result.resolved["response_shape"] = raw_shape.value

    semantic_installment = result.resolved.get("installment_type")
    if semantic_installment:
        result.evidence_fields = evidence_fields_for_installment(semantic_installment)

    return result
