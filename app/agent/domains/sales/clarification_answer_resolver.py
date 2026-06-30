from typing import Any

from app.agent.domains.sales.slot_definitions import SLOT_DEFINITIONS
from app.agent.domains.sales.slot_resolvers import SLOT_RESOLVER_REGISTRY
from app.agent.domains.sales.temporal_interpreter import SalesTemporalInterpreter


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
        if expected_slot == "temporal" and self.llm is not None:
            interpreter = SalesTemporalInterpreter(self.llm)
            interpreted = await interpreter.interpret(
                user_message=user_message,
                planning_context=planning_context,
                temporal_scope={},
                temporal_hint=user_message,
            )
            if not interpreted.get("needs_clarification"):
                return dict(interpreted.get("temporal_scope") or {})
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
