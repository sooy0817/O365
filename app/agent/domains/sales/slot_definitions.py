from dataclasses import dataclass


@dataclass(frozen=True)
class SlotDefinition:
    name: str
    description: str
    examples: tuple[str, ...]
    resolver_key: str
    option_provider_key: str | None = None
    multi_valued: bool = False


SLOT_DEFINITIONS: dict[str, SlotDefinition] = {
    "temporal": SlotDefinition(
        name="temporal",
        description="조회 기간",
        examples=("이번 주", "저번 분기", "3일 이내", "2026년 2분기"),
        resolver_key="temporal",
        option_provider_key="temporal_shortcuts",
    ),
    "collection_timing": SlotDefinition(
        name="collection_timing",
        description="수금 금액의 기준 상태",
        examples=("예정 수금액", "실제 수금액", "미수금", "연체 수금"),
        resolver_key="collection_timing",
        option_provider_key="collection_timing_shortcuts",
    ),
    "group_by": SlotDefinition(
        name="group_by",
        description="집계해서 볼 기준",
        examples=("담당자별", "부서별", "계약상태별", "날짜별"),
        resolver_key="group_by",
        option_provider_key="group_by_shortcuts",
    ),
    "group_date_field": SlotDefinition(
        name="group_date_field",
        description="날짜 그룹 기준 필드",
        examples=("입찰 마감일", "계약 예정일", "프로젝트 종료일"),
        resolver_key="group_date_field",
        option_provider_key="group_date_field_shortcuts",
    ),
    "project_identifier": SlotDefinition(
        name="project_identifier",
        description="조회할 사업을 식별할 정보",
        examples=("삼성 캠퍼스 구축 사업", "PRJ-1234"),
        resolver_key="project_identifier",
    ),
    "requested_fields": SlotDefinition(
        name="requested_fields",
        description="사업에서 보고 싶은 정보 항목",
        examples=("사업금액", "담당자", "계약예정일"),
        resolver_key="requested_fields",
        option_provider_key="requested_field_shortcuts",
        multi_valued=True,
    ),
    "list_scope": SlotDefinition(
        name="list_scope",
        description="사업 목록을 좁히는 조회 기준",
        examples=("이번 달 진행중인 사업", "김 담당 사업", "계약 예정 사업"),
        resolver_key="list_scope",
        option_provider_key="list_scope_shortcuts",
    ),
}


SLOT_PRIORITY: dict[str, int] = {
    "project_identifier": 10,
    "group_by": 20,
    "group_date_field": 30,
    "temporal": 40,
    "collection_timing": 50,
    "requested_fields": 60,
    "list_scope": 70,
}
