from __future__ import annotations

from dataclasses import dataclass

from app.agent.domains.sales.sales_semantics import (
    CollectionState,
    DateRole,
    InstallmentType,
    normalize_collection_state,
    normalize_date_role,
    normalize_installment_type,
)


@dataclass(frozen=True)
class InstallmentPolicy:
    date_fields: dict[DateRole, str]
    amount_metric: str
    evidence_fields: tuple[str, ...]


INSTALLMENT_POLICIES: dict[InstallmentType, InstallmentPolicy] = {
    InstallmentType.ADVANCE: InstallmentPolicy(
        date_fields={
            DateRole.DUE: "advance_due_date",
            DateRole.COLLECTED: "advance_collected_date",
        },
        amount_metric="advance_amount",
        evidence_fields=(
            "advance_due_date",
            "advance_collected_date",
            "advance_amount",
        ),
    ),
    InstallmentType.INTERIM: InstallmentPolicy(
        date_fields={
            DateRole.DUE: "interim_due_date",
            DateRole.COLLECTED: "interim_collected_date",
        },
        amount_metric="interim_amount",
        evidence_fields=(
            "interim_due_date",
            "interim_collected_date",
            "interim_amount",
        ),
    ),
    InstallmentType.BALANCE: InstallmentPolicy(
        date_fields={
            DateRole.DUE: "balance_due_date",
            DateRole.COLLECTED: "balance_collected_date",
        },
        amount_metric="balance_amount",
        evidence_fields=(
            "balance_due_date",
            "balance_collected_date",
            "balance_amount",
        ),
    ),
}

DATE_FIELD_TO_BINDING: dict[str, tuple[InstallmentType, DateRole]] = {
    field: (installment_type, date_role)
    for installment_type, policy in INSTALLMENT_POLICIES.items()
    for date_role, field in policy.date_fields.items()
}
DATE_FIELD_TO_BINDING["tax_invoice_date"] = (InstallmentType.UNKNOWN, DateRole.ISSUE)


def installment_policy(value: object) -> InstallmentPolicy | None:
    installment_type = normalize_installment_type(value)
    if installment_type is None:
        return None
    return INSTALLMENT_POLICIES.get(installment_type)


def amount_metric_for_installment(value: object) -> str | None:
    policy = installment_policy(value)
    return policy.amount_metric if policy is not None else None


def evidence_fields_for_installment(value: object) -> list[str]:
    policy = installment_policy(value)
    return list(policy.evidence_fields) if policy is not None else []


def date_field_for(
    installment_type_value: object,
    date_role_value: object,
) -> str | None:
    policy = installment_policy(installment_type_value)
    date_role = normalize_date_role(date_role_value)
    if policy is None or date_role is None:
        return None
    return policy.date_fields.get(date_role)


def resolve_date_field_binding(
    field: object,
) -> tuple[InstallmentType | None, DateRole | None]:
    normalized = str(field or "").strip()
    if not normalized:
        return None, None
    binding = DATE_FIELD_TO_BINDING.get(normalized)
    if binding is None:
        return None, None
    return binding


def collection_filters_for_state(value: object) -> dict[str, bool]:
    state = normalize_collection_state(value)
    if state in {CollectionState.UNCOLLECTED, CollectionState.OVERDUE}:
        return {"uncollected_only": True}
    return {}
