from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldAlias:
    field: str
    label: str
    aliases: tuple[str, ...]


DATE_BASIS_ALIASES: tuple[FieldAlias, ...] = (
    FieldAlias(
        field="bid_due_date",
        label="입찰 마감일",
        aliases=("입찰마감", "입찰마감일", "입찰기한", "입찰마감기한"),
    ),
    FieldAlias(
        field="proposal_due_date",
        label="제안서 제출일",
        aliases=("제안서제출", "제안서제출일", "제안마감", "제안서마감"),
    ),
    FieldAlias(
        field="contract_due_date",
        label="계약 예정일",
        aliases=("계약예정", "계약예정일", "계약마감"),
    ),
    FieldAlias(
        field="contract_date",
        label="계약일",
        aliases=("계약일", "계약된날", "계약체결일"),
    ),
    FieldAlias(
        field="start_due_date",
        label="착수 예정일",
        aliases=("착수예정", "착수예정일", "착수일정"),
    ),
    FieldAlias(
        field="project_end_date",
        label="프로젝트 종료일",
        aliases=("프로젝트종료", "종료예정", "종료일", "사업종료"),
    ),
    FieldAlias(
        field="advance_due_date",
        label="선금 예정일",
        aliases=("선금예정", "선금일정"),
    ),
    FieldAlias(
        field="interim_due_date",
        label="중도금 예정일",
        aliases=("중도금예정", "중도금일정"),
    ),
    FieldAlias(
        field="balance_due_date",
        label="잔금 예정일",
        aliases=("잔금예정", "잔금일정"),
    ),
    FieldAlias(
        field="tax_invoice_date",
        label="세금계산서 발행일",
        aliases=("세금계산서발행", "계산서발행"),
    ),
    FieldAlias(
        field="collection_due",
        label="수금 예정일",
        aliases=("수금예정", "예상수금", "수금일정"),
    ),
)

DATE_FIELD_BASIS_VALUES = frozenset(item.field for item in DATE_BASIS_ALIASES)

DATE_FIELD_BASIS_VALUES = {
    item.field
    for item in DATE_BASIS_ALIASES
}

REQUESTED_FIELD_ALIASES: tuple[FieldAlias, ...] = (
    FieldAlias(
        field="business_amount",
        label="사업금액",
        aliases=("사업금액", "금액", "매출액", "계약금액"),
    ),
    FieldAlias(
        field="owner_name",
        label="담당자",
        aliases=("담당자", "영업담당자"),
    ),
    FieldAlias(
        field="department",
        label="부서",
        aliases=("부서", "팀"),
    ),
    FieldAlias(
        field="contract_status",
        label="계약상태",
        aliases=("계약상태",),
    ),
    FieldAlias(
        field="collection_status",
        label="수금상태",
        aliases=("수금상태",),
    ),
    FieldAlias(
        field="inspection_status",
        label="검수상태",
        aliases=("검수상태",),
    ),
)

REQUESTED_FIELD_VALUES = frozenset(item.field for item in REQUESTED_FIELD_ALIASES)


def normalize_text(text: str) -> str:
    return "".join(str(text).split())


def infer_date_basis_from_text(user_message: str) -> str | None:
    normalized = normalize_text(user_message)

    for item in DATE_BASIS_ALIASES:
        if any(alias in normalized for alias in item.aliases):
            return item.field

    return None


def date_basis_prompt_lines() -> str:
    return "\n".join(
        f"- {item.label}: {item.field}"
        for item in DATE_BASIS_ALIASES
    )


def date_basis_alias_prompt_lines() -> str:
    return "\n".join(
        f"- {item.label} 표현({', '.join(item.aliases)}) -> date_basis=\"{item.field}\""
        for item in DATE_BASIS_ALIASES
    )


def requested_field_prompt_lines() -> str:
    return "\n".join(
        f"- {item.label} 표현({', '.join(item.aliases)}) -> {item.field}"
        for item in REQUESTED_FIELD_ALIASES
    )


def normalize_requested_field(field: str) -> str:
    normalized = normalize_text(field)

    for item in REQUESTED_FIELD_ALIASES:
        candidates = (
            item.field,
            item.label,
            *item.aliases,
        )

        if any(normalized == normalize_text(candidate) for candidate in candidates):
            return item.field

    return field


def normalize_requested_fields(fields: list[str] | None) -> list[str]:
    normalized_fields: list[str] = []

    for field in fields or []:
        normalized = normalize_requested_field(field)
        if normalized not in normalized_fields:
            normalized_fields.append(normalized)

    return normalized_fields
