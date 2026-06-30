from typing import Protocol

from app.agent.contracts import AgentDomain


class DomainRouteValidator(Protocol):
    async def score(
        self,
        *,
        user_message: str,
        active_domain: AgentDomain | None,
    ) -> tuple[float, str]:
        ...
