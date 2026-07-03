from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SalesSchemaConcept:
    field: str
    label: str
    kind: str
    aliases: tuple[str, ...]
    metric: str | None = None


SCHEMA_CONCEPTS: tuple[SalesSchemaConcept, ...] = (
    SalesSchemaConcept(
        field="business_amount",
        label="\uc0ac\uc5c5\uae08\uc561",
        kind="amount",
        aliases=("\uc0ac\uc5c5\uae08\uc561", "\ub9e4\ucd9c\uc561", "\uacc4\uc57d\uae08\uc561", "\uc0ac\uc5c5\uaddc\ubaa8"),
        metric="business_amount",
    ),
    SalesSchemaConcept(
        field="advance_amount",
        label="\uc120\uae08\uc561",
        kind="amount",
        aliases=("\uc120\uae08\uc561", "\uc120\uae08"),
        metric="advance_amount",
    ),
    SalesSchemaConcept(
        field="interim_amount",
        label="\uc911\ub3c4\uae08\uc561",
        kind="amount",
        aliases=("\uc911\ub3c4\uae08\uc561", "\uc911\ub3c4\uae08"),
        metric="interim_amount",
    ),
    SalesSchemaConcept(
        field="balance_amount",
        label="\uc794\uae08\uc561",
        kind="amount",
        aliases=("\uc794\uae08\uc561", "\uc794\uae08"),
        metric="balance_amount",
    ),
    SalesSchemaConcept(
        field="proposal_due_date",
        label="\uc81c\uc548\uc11c \uc81c\ucd9c\uc77c",
        kind="date",
        aliases=("\uc81c\uc548\uc11c\uc81c\ucd9c\uc77c", "\uc81c\uc548\uc81c\ucd9c\uc77c", "\uc81c\uc548\ub9c8\uac10"),
    ),
    SalesSchemaConcept(
        field="balance_due_date",
        label="\uc794\uae08 \uc608\uc815\uc77c",
        kind="date",
        aliases=("\uc794\uae08\uc608\uc815\uc77c", "\uc794\uae08\uc77c\uc815", "\uc794\uae08\ub9c8\uac10"),
    ),
)


class SalesSchemaLinker:
    """Build non-binding schema evidence from user wording."""

    def link(self, user_message: str, planning_context: dict[str, Any] | None = None) -> dict[str, Any]:
        normalized = self._normalize(user_message)
        candidates: list[dict[str, Any]] = []
        matched_spans: list[tuple[int, int]] = []

        for concept in SCHEMA_CONCEPTS:
            for alias in sorted(concept.aliases, key=len, reverse=True):
                normalized_alias = self._normalize(alias)
                start = normalized.find(normalized_alias)
                if start < 0:
                    continue
                end = start + len(normalized_alias)
                candidates.append(
                    {
                        "field": concept.field,
                        "label": concept.label,
                        "kind": concept.kind,
                        "metric": concept.metric,
                        "matched_text": alias,
                        "match_type": "lexical",
                        "confidence": 0.98 if normalized_alias == self._normalize(concept.label) else 0.9,
                        "binding": "evidence_only",
                    }
                )
                matched_spans.append((start, end))
                break

        candidates = self._dedupe_candidates(candidates)
        aggregate_signal = self._aggregate_signal(normalized)
        return {
            "candidates": candidates,
            "primary": candidates[0] if candidates else None,
            "operation_hints": {
                "aggregate": aggregate_signal,
                "aggregation": "sum" if aggregate_signal else None,
            },
            "unmapped_terms": self._unmapped_terms(normalized, matched_spans),
            "policy": "schema candidates are evidence, not hard constraints",
        }

    @staticmethod
    def _normalize(value: str) -> str:
        return "".join(str(value or "").split()).casefold()

    @staticmethod
    def _dedupe_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        deduped: dict[tuple[str, str], dict[str, Any]] = {}
        for candidate in candidates:
            key = (str(candidate.get("field")), str(candidate.get("kind")))
            current = deduped.get(key)
            if current is None or float(candidate.get("confidence") or 0) > float(current.get("confidence") or 0):
                deduped[key] = candidate
        return sorted(
            deduped.values(),
            key=lambda item: (float(item.get("confidence") or 0), len(str(item.get("matched_text") or ""))),
            reverse=True,
        )

    @staticmethod
    def _aggregate_signal(normalized: str) -> bool:
        cues = (
            "\ucd1d",
            "\ucd1d\uc561",
            "\ud569\uacc4",
            "\ud569\uc0b0",
            "\uc804\uccb4\uc561",
            "\uc5bc\ub9c8",
            "\uc5bc\ub9c8\ub098",
            "total",
            "sum",
        )
        return any(cue in normalized for cue in cues)

    @staticmethod
    def _unmapped_terms(normalized: str, matched_spans: list[tuple[int, int]]) -> list[str]:
        uncovered = normalized
        for start, end in sorted(matched_spans, reverse=True):
            uncovered = uncovered[:start] + " " + uncovered[end:]
        return [term for term in uncovered.split() if len(term) >= 2][:5]
