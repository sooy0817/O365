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
        self.classifier = self.llm.with_structured_output(ClarificationResolution)

    @staticmethod
    def _exact_match(
        user_message: str,
        pending: PendingClarification,
    ) -> ClarificationResolution | None:
        normalized = "".join(user_message.split()).casefold()
        for index, option in enumerate(pending.options, start=1):
            candidates = {
                str(index),
                "".join(option.id.split()).casefold(),
                "".join(option.label.split()).casefold(),
            }
            if normalized in candidates:
                return ClarificationResolution(
                    decision=ClarificationDecision.RESOLVED,
                    selected_option_id=option.id,
                    confidence=1.0,
                    reason="선택지 번호 또는 라벨이 정확히 일치함",
                )
        return None

    async def resolve(
        self,
        user_message: str,
        pending: PendingClarification,
    ) -> ClarificationResolution:
        exact = self._exact_match(user_message, pending)
        if exact is not None:
            return exact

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
