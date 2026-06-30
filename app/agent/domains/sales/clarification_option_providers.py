from typing import Any

from app.agent.contracts import ClarificationOption


def build_temporal_shortcuts(_: dict[str, Any]) -> list[ClarificationOption]:
    return [
        ClarificationOption(
            id="this_month",
            label="이번 달",
            description="이번 달 기준으로 조회합니다.",
            arguments_patch={"period": "this_month"},
        ),
        ClarificationOption(
            id="last_month",
            label="지난달",
            description="지난달 기준으로 조회합니다.",
            arguments_patch={"period": "last_month"},
        ),
        ClarificationOption(
            id="this_year",
            label="올해",
            description="올해 기준으로 조회합니다.",
            arguments_patch={"period": "this_year"},
        ),
    ]


def build_collection_timing_shortcuts(current_arguments: dict[str, Any]) -> list[ClarificationOption]:
    base_patch = {
        key: value
        for key, value in current_arguments.items()
        if key != "collection_state"
    }
    return [
        ClarificationOption(
            id="due",
            label="예정 수금액",
            description="아직 받지 않았지만 예정된 수금 기준으로 봅니다.",
            arguments_patch={**base_patch, "collection_state": "due"},
        ),
        ClarificationOption(
            id="collected",
            label="실제 수금액",
            description="이미 수금 완료된 금액 기준으로 봅니다.",
            arguments_patch={**base_patch, "collection_state": "collected"},
        ),
        ClarificationOption(
            id="unpaid",
            label="미수금",
            description="아직 받지 못한 금액 기준으로 봅니다.",
            arguments_patch={**base_patch, "collection_state": "unpaid"},
        ),
    ]


def build_group_by_shortcuts(_: dict[str, Any]) -> list[ClarificationOption]:
    return [
        ClarificationOption(
            id="owner_name",
            label="담당자별",
            description="담당자 기준으로 묶어서 봅니다.",
            arguments_patch={"group_by": "owner_name"},
        ),
        ClarificationOption(
            id="department",
            label="부서별",
            description="부서 기준으로 묶어서 봅니다.",
            arguments_patch={"group_by": "department"},
        ),
        ClarificationOption(
            id="contract_status",
            label="계약상태별",
            description="계약 상태 기준으로 묶어서 봅니다.",
            arguments_patch={"group_by": "contract_status"},
        ),
    ]


def build_group_date_field_shortcuts(current_arguments: dict[str, Any]) -> list[ClarificationOption]:
    base_patch = {
        key: value
        for key, value in current_arguments.items()
        if key != "group_date_field"
    }
    base_patch["group_by"] = "date"
    return [
        ClarificationOption(
            id="bid_due_date",
            label="입찰 마감일",
            description="입찰 마감일 기준으로 날짜별 묶음을 만듭니다.",
            arguments_patch={**base_patch, "group_date_field": "bid_due_date"},
        ),
        ClarificationOption(
            id="contract_due_date",
            label="계약 예정일",
            description="계약 예정일 기준으로 날짜별 묶음을 만듭니다.",
            arguments_patch={**base_patch, "group_date_field": "contract_due_date"},
        ),
        ClarificationOption(
            id="project_end_date",
            label="프로젝트 종료일",
            description="프로젝트 종료일 기준으로 날짜별 묶음을 만듭니다.",
            arguments_patch={**base_patch, "group_date_field": "project_end_date"},
        ),
    ]


def build_requested_field_shortcuts(_: dict[str, Any]) -> list[ClarificationOption]:
    return [
        ClarificationOption(
            id="business_amount",
            label="사업금액",
            description="사업의 금액 정보를 조회합니다.",
            arguments_patch={"requested_fields": ["business_amount"]},
        ),
        ClarificationOption(
            id="owner_name",
            label="담당자",
            description="사업 담당자 정보를 조회합니다.",
            arguments_patch={"requested_fields": ["owner_name"]},
        ),
        ClarificationOption(
            id="contract_due_date",
            label="계약예정일",
            description="사업의 계약 예정일을 조회합니다.",
            arguments_patch={"requested_fields": ["contract_due_date"]},
        ),
    ]


def build_list_scope_shortcuts(_: dict[str, Any]) -> list[ClarificationOption]:
    return build_temporal_shortcuts({})


OPTION_PROVIDER_REGISTRY = {
    "temporal_shortcuts": build_temporal_shortcuts,
    "collection_timing_shortcuts": build_collection_timing_shortcuts,
    "group_by_shortcuts": build_group_by_shortcuts,
    "group_date_field_shortcuts": build_group_date_field_shortcuts,
    "requested_field_shortcuts": build_requested_field_shortcuts,
    "list_scope_shortcuts": build_list_scope_shortcuts,
}


def build_option_candidates(
    option_provider_key: str | None,
    *,
    current_arguments: dict[str, Any],
) -> list[ClarificationOption]:
    if not option_provider_key:
        return []
    provider = OPTION_PROVIDER_REGISTRY.get(option_provider_key)
    if provider is None:
        return []
    return provider(current_arguments)
