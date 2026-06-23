import os
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from app.agent.contracts import AgentDomain, RouteDecision, RouteSource
from app.agent.routing.follow_up import is_calendar_follow_up
from app.agent.routing.router_prompt import build_router_prompt
from app.observability.langfuse_tracing import get_langchain_config

load_dotenv()


class O365Router:
    def __init__(self, llm: Any | None = None):
        self.llm = llm or ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            api_key=os.getenv("OPENAI_API_KEY"),
        )
        self.classifier = self.llm.with_structured_output(RouteDecision)

    async def route(
        self,
        user_message: str,
        active_domain: AgentDomain | None = None,
    ) -> RouteDecision:
        if (
            active_domain == AgentDomain.CALENDAR
            and is_calendar_follow_up(user_message)
        ):
            return RouteDecision(
                domain=AgentDomain.CALENDAR,
                confidence=1.0,
                reason="Calendar 대화의 짧은 후속 응답",
                source=RouteSource.ACTIVE_DOMAIN,
            )

        result = await self.classifier.ainvoke(
            [
                ("system", build_router_prompt(active_domain=active_domain)),
                ("user", user_message),
            ],
            config=get_langchain_config(
                tags=["router"],
                metadata={
                    "component": "o365-router",
                    "active_domain": (
                        active_domain.value if active_domain else None
                    ),
                },
            ),
        )

        if isinstance(result, RouteDecision):
            return result.model_copy(update={"source": RouteSource.ROUTER})

        decision = RouteDecision.model_validate(result)
        return decision.model_copy(update={"source": RouteSource.ROUTER})
