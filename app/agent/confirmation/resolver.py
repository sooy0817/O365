import os
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from app.agent.confirmation.prompt import build_confirmation_prompt
from app.agent.contracts import ConfirmationResolution, PendingAction
from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


class ConfirmationResolver:
    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.classifier = self.llm.with_structured_output(ConfirmationResolution)

    async def resolve(
        self,
        user_message: str,
        pending_action: PendingAction,
    ) -> ConfirmationResolution:
        result = await self.classifier.ainvoke(
            [
                ("system", build_confirmation_prompt(pending_action)),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["confirmation"],
                metadata={
                    "component": "confirmation-resolver",
                    "domain": pending_action.domain.value,
                    "action": pending_action.action,
                    "action_id": pending_action.action_id,
                },
            ),
        )

        if isinstance(result, ConfirmationResolution):
            return result
        return ConfirmationResolution.model_validate(result)
