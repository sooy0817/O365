from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RequirementPolicy:
    policy_id: str
    when: dict[str, Any]
    required_slots: tuple[str, ...]
    reason: str
    priority: int = 100


REQUIREMENT_POLICIES: tuple[RequirementPolicy, ...] = (
    RequirementPolicy(
        policy_id="project_field_requires_identifier",
        when={"response_shape": "project_field"},
        required_slots=("project_identifier", "requested_fields"),
        reason="특정 사업 상세 조회에는 사업 식별 정보와 조회 필드가 필요합니다.",
        priority=10,
    ),
    RequirementPolicy(
        policy_id="project_list_requires_scope",
        when={"response_shape": "project_list"},
        required_slots=("list_scope",),
        reason="사업 목록 조회에는 범위를 좁힐 기준이 필요합니다.",
        priority=20,
    ),
    RequirementPolicy(
        policy_id="group_summary_requires_group_by",
        when={"response_shape": "group_summary"},
        required_slots=("group_by",),
        reason="그룹 요약에는 무엇을 기준으로 묶을지 필요합니다.",
        priority=30,
    ),
    RequirementPolicy(
        policy_id="date_group_requires_date_field",
        when={"response_shape": "group_summary", "group_by": "date"},
        required_slots=("group_date_field",),
        reason="날짜별 묶음에는 어떤 날짜 기준으로 볼지 필요합니다.",
        priority=40,
    ),
    RequirementPolicy(
        policy_id="collection_metric_requires_temporal_and_timing",
        when={"metric": "collection_amount"},
        required_slots=("temporal", "collection_timing"),
        reason="수금 금액 집계에는 기간과 수금 기준 상태가 필요합니다.",
        priority=50,
    ),
)
