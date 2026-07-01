import os
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from app.agent.clarification.prompt import build_clarification_prompt
from app.agent.contracts import (
    ClarificationDecision,
    ClarificationResolution,
    PendingClarification,
)
from app.observability.langfuse_tracing import get_langchain_config, trace_step

load_dotenv()


class ClarificationResolver:
    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.classifier = self.llm.with_structured_output(
            ClarificationResolution,
            method="function_calling",
        )

    @staticmethod
    def _normalize(value: str) -> str:
        return "".join(str(value or "").split()).casefold()

    @classmethod
    def _exact_match(
        cls,
        user_message: str,
        pending: PendingClarification,
    ) -> ClarificationResolution | None:
        normalized = cls._normalize(user_message)
        for index, option in enumerate(pending.options, start=1):
            option_id = cls._normalize(option.id)
            option_label = cls._normalize(option.label)
            if normalized in {str(index), option_id, option_label}:
                return ClarificationResolution(
                    decision=ClarificationDecision.RESOLVED,
                    selected_option_id=option.id,
                    confidence=1.0,
                    reason="선택지 번호 또는 이름이 정확히 일치함",
                )
        return None

    @classmethod
    def _soft_match(
        cls,
        user_message: str,
        pending: PendingClarification,
    ) -> ClarificationResolution | None:
        normalized = cls._normalize(user_message)
        if not normalized:
            return None

        matched_option_id = None
        for option in pending.options:
            option_id = cls._normalize(option.id)
            option_label = cls._normalize(option.label)
            if option_label and option_label in normalized:
                if matched_option_id and matched_option_id != option.id:
                    return None
                matched_option_id = option.id
            elif option_id and option_id in normalized:
                if matched_option_id and matched_option_id != option.id:
                    return None
                matched_option_id = option.id

        if matched_option_id is None:
            return None

        return ClarificationResolution(
            decision=ClarificationDecision.RESOLVED,
            selected_option_id=matched_option_id,
            confidence=0.92,
            reason="사용자 답변에 선택지 의미가 포함되어 있음",
        )

    @staticmethod
    def _trace_meta(pending: PendingClarification) -> dict[str, Any]:
        return {
            "component": "clarification-resolver",
            "domain": pending.domain.value,
            "clarification_id": pending.clarification_id,
            "clarification_type": pending.clarification_type,
            "expected_slot": pending.expected_slot,
            "target_tool": pending.target_tool,
            "allow_free_text": pending.allow_free_text,
            "option_count": len(pending.options),
            "option_ids": [option.id for option in pending.options],
            "option_labels": [option.label for option in pending.options],
            "missing_information": pending.missing_information,
            "confidence_meta": pending.confidence_meta,
            "route_candidates": pending.route_candidates,
        }

    @staticmethod
    def _resolution_meta(resolution: ClarificationResolution) -> dict[str, Any]:
        return {
            "decision": resolution.decision.value,
            "selected_option_id": resolution.selected_option_id,
            "confidence": resolution.confidence,
            "reason": resolution.reason,
            "arguments_patch": resolution.arguments_patch,
        }

    async def resolve(
        self,
        user_message: str,
        pending: PendingClarification,
    ) -> ClarificationResolution:
        with trace_step(
            name="clarification-resolution",
            input_data={"user_message": user_message},
            metadata=self._trace_meta(pending),
            tags=["clarification", "resolver"],
        ) as trace:
            exact = self._exact_match(user_message, pending)
            if exact is not None:
                trace.update(output=self._resolution_meta(exact))
                return exact

            try:
                result = await self.classifier.ainvoke(
                    [
                        ("system", build_clarification_prompt(pending)),
                        ("user", user_message),
                    ],
                    config=get_langchain_config(
                        tags=["clarification"],
                        metadata=self._trace_meta(pending),
                    ),
                )
                resolution = (
                    result
                    if isinstance(result, ClarificationResolution)
                    else ClarificationResolution.model_validate(result)
                )
                trace.update(output=self._resolution_meta(resolution))
                return resolution
            except Exception as error:
                print("[Clarification Resolver LLM Error]", repr(error))
                trace.update(
                    metadata={"llm_error": type(error).__name__},
                    level="WARNING",
                )

            soft = self._soft_match(user_message, pending)
            if soft is not None:
                trace.update(output=self._resolution_meta(soft))
                return soft

            resolution = ClarificationResolution(
                decision=ClarificationDecision.REASK,
                confidence=0.0,
                reason="Unable to determine a clarification answer confidently.",
            )
            trace.update(output=self._resolution_meta(resolution))
            return resolution

        return ClarificationResolution(
            decision=ClarificationDecision.REASK,
            confidence=0.0,
            reason="LLM과 보조 매칭으로도 의도를 확정하지 못함",
        )
