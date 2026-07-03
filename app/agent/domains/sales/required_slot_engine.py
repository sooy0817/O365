from dataclasses import dataclass

from app.agent.domains.sales.requirement_context import SalesRequirementContext
from app.agent.domains.sales.requirement_policies import (
    REQUIREMENT_POLICIES,
    RequirementPolicy,
)
from app.agent.domains.sales.slot_definitions import SLOT_PRIORITY


@dataclass(frozen=True)
class RequiredSlotResult:
    primary_slot: str
    missing_slots: list[str]
    reason: str


class SalesRequiredSlotEngine:
    def evaluate(
        self,
        context: SalesRequirementContext,
    ) -> RequiredSlotResult | None:
        missing_slots: list[str] = []
        selected_reason = ""

        for policy in sorted(REQUIREMENT_POLICIES, key=lambda item: item.priority):
            if not self._matches_policy(policy, context):
                continue
            for slot_name in policy.required_slots:
                if slot_name not in missing_slots and not self._has_slot(slot_name, context):
                    missing_slots.append(slot_name)
                    if not selected_reason:
                        selected_reason = policy.reason

        if not missing_slots:
            return None

        primary_slot = self._choose_primary_slot(missing_slots)
        return RequiredSlotResult(
            primary_slot=primary_slot,
            missing_slots=missing_slots,
            reason=selected_reason or "실행에 필요한 정보가 부족합니다.",
        )

    @staticmethod
    def _matches_policy(
        policy: RequirementPolicy,
        context: SalesRequirementContext,
    ) -> bool:
        for key, expected in policy.when.items():
            if getattr(context, key, context.current_arguments.get(key)) != expected:
                return False
        return True

    @staticmethod
    def _has_slot(slot_name: str, context: SalesRequirementContext) -> bool:
        args = context.current_arguments
        if slot_name == "project_identifier":
            return bool(args.get("project_id") or args.get("project_name"))
        if slot_name == "requested_fields":
            return bool(args.get("requested_fields"))
        if slot_name == "list_scope":
            if SalesRequiredSlotEngine._needs_relative_temporal_scope(context):
                return False
            return bool(
                any(value not in (None, "", [], False) for value in (context.slot_frame.get("filters") or {}).values())
                or args.get("collection_state") in {"due", "collected", "unpaid", "overdue"}
                or any(args.get(key) not in (None, "", []) for key in ("period", "date_from", "date_to", "within_days", "all_time"))
            )
        if slot_name == "temporal":
            return any(args.get(key) not in (None, "", []) for key in ("period", "date_from", "date_to", "within_days", "all_time"))
        if slot_name == "collection_timing":
            return args.get("collection_state") in {"due", "collected", "unpaid", "overdue"}
        if slot_name == "group_by":
            return bool(args.get("group_by"))
        if slot_name == "group_date_field":
            return bool(args.get("group_date_field"))
        return True

    @staticmethod
    def _choose_primary_slot(missing_slots: list[str]) -> str:
        return min(missing_slots, key=lambda slot_name: SLOT_PRIORITY.get(slot_name, 999))

    @staticmethod
    def _needs_relative_temporal_scope(context: SalesRequirementContext) -> bool:
        if context.response_shape != "project_list":
            return False
        normalized = "".join(str(context.user_message or "").split()).casefold()
        has_recent_signal = any(
            token in normalized
            for token in (
                "최근",
                "최신",
                "요즘",
                "latest",
                "recent",
                "current",
            )
        )
        if not has_recent_signal:
            return False
        return not any(
            context.current_arguments.get(key) not in (None, "", [])
            for key in ("period", "date_from", "date_to", "within_days", "all_time")
        )
