from dataclasses import dataclass
from typing import Any

from app.agent.contracts import (
    AgentDomain,
    DomainCandidateScore,
    RouteAssessment,
    RouteDecision,
)


@dataclass(frozen=True)
class RouteValidationConfig:
    min_combined_confidence: float = 0.70
    min_validator_confidence: float = 0.60
    min_margin: float = 0.12
    router_weight: float = 0.45
    validator_weight: float = 0.55


class RouteValidator:
    def __init__(
        self,
        *,
        validators: dict[AgentDomain, Any],
        config: RouteValidationConfig | None = None,
    ):
        self.validators = validators
        self.config = config or RouteValidationConfig()

    async def assess(
        self,
        *,
        user_message: str,
        router_decision: RouteDecision,
        active_domain: AgentDomain | None,
    ) -> RouteAssessment:
        candidate_domains = self._candidate_domains(router_decision.domain)
        router_scores = self._router_scores(router_decision, candidate_domains)

        candidates: list[DomainCandidateScore] = []
        for domain in candidate_domains:
            validator = self.validators.get(domain)
            if validator is None:
                continue
            validator_confidence, reason = await validator.score(
                user_message=user_message,
                active_domain=active_domain,
            )
            router_confidence = router_scores.get(domain, 0.0)
            combined_confidence = (
                self.config.router_weight * router_confidence
                + self.config.validator_weight * validator_confidence
            )
            candidates.append(
                DomainCandidateScore(
                    domain=domain,
                    router_confidence=router_confidence,
                    validator_confidence=validator_confidence,
                    combined_confidence=combined_confidence,
                    reason=reason,
                )
            )

        if not candidates:
            return RouteAssessment(
                selected_domain=router_decision.domain,
                candidates=[],
                ambiguity_level="high",
                needs_clarification=True,
                clarification_reason="No route validators were available.",
                confidence_margin=0.0,
            )

        candidates.sort(key=lambda item: item.combined_confidence, reverse=True)
        top = candidates[0]
        second = candidates[1] if len(candidates) > 1 else None
        margin = (
            top.combined_confidence - second.combined_confidence
            if second is not None
            else top.combined_confidence
        )

        needs_clarification = False
        reasons: list[str] = []
        if top.combined_confidence < self.config.min_combined_confidence:
            needs_clarification = True
            reasons.append("combined confidence is below threshold")
        if top.validator_confidence < self.config.min_validator_confidence:
            needs_clarification = True
            reasons.append("validator confidence is below threshold")
        if second is not None and margin < self.config.min_margin:
            needs_clarification = True
            reasons.append("top candidate margin is too small")

        ambiguity_level = "low"
        if top.combined_confidence < 0.55:
            ambiguity_level = "high"
        elif second is not None and margin < self.config.min_margin:
            ambiguity_level = "medium"

        return RouteAssessment(
            selected_domain=None if needs_clarification else top.domain,
            candidates=candidates,
            ambiguity_level=ambiguity_level,
            needs_clarification=needs_clarification,
            clarification_reason=(
                ", ".join(reasons) if reasons else None
            ),
            confidence_margin=margin,
        )

    @staticmethod
    def _candidate_domains(router_domain: AgentDomain) -> list[AgentDomain]:
        if router_domain in {AgentDomain.SALES, AgentDomain.LISTS}:
            return [AgentDomain.SALES, AgentDomain.LISTS]
        if router_domain == AgentDomain.GENERAL:
            return [AgentDomain.SALES, AgentDomain.LISTS]
        return [router_domain]

    @staticmethod
    def _router_scores(
        router_decision: RouteDecision,
        candidate_domains: list[AgentDomain],
    ) -> dict[AgentDomain, float]:
        selected = router_decision.domain
        if len(candidate_domains) == 1:
            return {selected: router_decision.confidence}
        remainder = max(0.0, 1.0 - router_decision.confidence)
        non_selected = [domain for domain in candidate_domains if domain != selected]
        share = remainder / len(non_selected) if non_selected else 0.0
        scores = {domain: share for domain in candidate_domains}
        scores[selected] = router_decision.confidence
        return scores
