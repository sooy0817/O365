from typing import Any
from datetime import datetime
from zoneinfo import ZoneInfo

from app.agent.domains.sales.slot_definitions import SLOT_DEFINITIONS
from app.agent.domains.sales.slot_resolvers import SLOT_RESOLVER_REGISTRY
from app.agent.domains.sales.temporal_interpreter import SalesTemporalInterpreter
from app.agent.domains.sales.temporal_resolver import SalesTemporalResolver


class SalesClarificationAnswerResolver:
    def __init__(self, llm: Any | None = None):
        self.llm = llm

    async def resolve(
        self,
        *,
        expected_slot: str | None,
        user_message: str,
        planning_context: dict[str, Any],
        base_arguments: dict[str, Any],
    ) -> dict[str, Any]:
        if not expected_slot:
            return {}
        if expected_slot in {"temporal", "list_scope"}:
            current_bound = self._resolve_current_point_scope(
                user_message,
                base_arguments=base_arguments,
            )
            if current_bound:
                return current_bound
        if expected_slot in {"temporal", "list_scope"} and self.llm is not None:
            interpreter = SalesTemporalInterpreter(self.llm)
            interpreted = await interpreter.interpret(
                user_message=user_message,
                planning_context=planning_context,
                temporal_scope={},
                temporal_hint=user_message,
            )
            if not interpreted.get("needs_clarification"):
                return dict(interpreted.get("temporal_scope") or {})
        if expected_slot in {"temporal", "list_scope"}:
            deterministic_scope = SalesTemporalResolver().resolve(
                {"raw_expression": user_message}
            )
            if any(
                deterministic_scope.get(key) not in (None, "", [])
                for key in ("period", "date_from", "date_to", "within_days", "all_time")
            ):
                return deterministic_scope
            return {}
        slot_definition = SLOT_DEFINITIONS.get(expected_slot)
        if slot_definition is None:
            return {}
        resolver = SLOT_RESOLVER_REGISTRY.get(slot_definition.resolver_key)
        if resolver is None:
            return {}
        return resolver(
            user_message=user_message,
            slot_definition=slot_definition,
            planning_context=planning_context,
            base_arguments=base_arguments,
        )

    @staticmethod
    def _resolve_current_point_scope(
        user_message: str,
        *,
        base_arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized = "".join(str(user_message or "").split()).casefold()
        cues = (
            "\uc624\ub298",
            "\uc624\ub298\uae30\uc900",
            "\ud604\uc7ac\uae30\uc900",
            "\uc9c0\uae08\uae30\uc900",
            "\uc624\ub298\uc2dc\uc810",
            "\ud604\uc7ac\uc2dc\uc810",
            "\uc9c0\uae08\uc2dc\uc810",
        )
        if not any(cue in normalized for cue in cues):
            return {}
        today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
        base_arguments = dict(base_arguments or {})
        sort_direction = str(base_arguments.get("sort_direction") or "").casefold()
        has_rank_limit = base_arguments.get("top") not in (None, "", [])
        has_rank_signal = any(
            cue in normalized
            for cue in ("\ucd5c\uadfc", "\ucd5c\uc2e0", "latest", "recent")
        ) and any(character.isdigit() for character in normalized)
        if has_rank_limit and sort_direction == "desc":
            return {
                "date_to": today,
                "period_label": f"{today} \uae30\uc900",
            }
        if has_rank_signal:
            return {
                "date_to": today,
                "period_label": f"{today} \uae30\uc900",
            }
        return {
            "date_from": today,
            "date_to": today,
            "period_label": f"{today} \uae30\uc900",
        }
