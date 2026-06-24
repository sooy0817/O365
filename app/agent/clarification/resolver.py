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
from app.observability.langfuse_tracing import get_langchain_config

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

    async def resolve(
        self,
        user_message: str,
        pending: PendingClarification,
    ) -> ClarificationResolution:
        exact = self._exact_match(user_message, pending)
        if exact is not None:
            return exact

        try:
            result = await self.classifier.ainvoke(
                [
                    ("system", build_clarification_prompt(pending)),
                    ("user", user_message),
                ],
                config=get_langchain_config(
                    tags=["clarification"],
                    metadata={
                        "component": "clarification-resolver",
                        "domain": pending.domain.value,
                        "clarification_id": pending.clarification_id,
                    },
                ),
            )
            if isinstance(result, ClarificationResolution):
                return result
            return ClarificationResolution.model_validate(result)
        except Exception as error:
            print("[Clarification Resolver LLM Error]", repr(error))

        soft = self._soft_match(user_message, pending)
        if soft is not None:
            return soft

        return ClarificationResolution(
            decision=ClarificationDecision.REASK,
            confidence=0.0,
            reason="LLM과 보조 매칭으로도 의도를 확정하지 못함",
        )
