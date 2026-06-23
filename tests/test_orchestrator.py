import unittest

from app.agent.contracts import AgentDomain, Channel, RouteDecision
from app.agent.orchestrator import O365Orchestrator


class FakeRouter:
    def __init__(self, domain=AgentDomain.GENERAL, error=None):
        self.domain = domain
        self.error = error
        self.calls = []

    async def route(self, user_message, active_domain=None):
        self.calls.append(
            {
                "user_message": user_message,
                "active_domain": active_domain,
            }
        )
        if self.error:
            raise self.error
        return RouteDecision(
            domain=self.domain,
            confidence=1.0,
            reason="test",
        )


class FakeAgent:
    def __init__(self, name):
        self.name = name
        self.calls = []

    async def run(self, **kwargs):
        self.calls.append(kwargs)
        return {"agent": self.name}


class OrchestratorTests(unittest.IsolatedAsyncioTestCase):
    async def test_calendar_requests_use_calendar_agent(self):
        router = FakeRouter(domain=AgentDomain.CALENDAR)
        calendar = FakeAgent("calendar")
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(router, calendar, legacy)

        result = await orchestrator.run(
            user_id="user-1",
            user_message="오늘 일정 알려줘",
            access_token="token",
            conversation_id="conversation-1",
            channel=Channel.WEB_TAB,
        )

        self.assertEqual(result, {"agent": "calendar"})
        self.assertEqual(len(calendar.calls), 1)
        self.assertEqual(len(legacy.calls), 0)
        self.assertEqual(
            calendar.calls[0]["thread_id"],
            "WEB_TAB:conversation-1",
        )

    async def test_non_calendar_requests_keep_using_legacy_agent(self):
        router = FakeRouter(domain=AgentDomain.TODO)
        calendar = FakeAgent("calendar")
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(router, calendar, legacy)

        result = await orchestrator.run(
            user_id="user-1",
            user_message="오늘 할 일 알려줘",
            access_token="token",
            conversation_id="conversation-1",
            channel=Channel.WEB_TAB,
        )

        self.assertEqual(result, {"agent": "legacy"})
        self.assertEqual(len(calendar.calls), 0)
        self.assertEqual(len(legacy.calls), 1)

    async def test_router_failure_falls_back_to_legacy_agent(self):
        router = FakeRouter(error=RuntimeError("router unavailable"))
        calendar = FakeAgent("calendar")
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(router, calendar, legacy)

        result = await orchestrator.run(
            user_id="user-1",
            user_message="오늘 일정 알려줘",
            access_token="token",
        )

        self.assertEqual(result, {"agent": "legacy"})
        self.assertEqual(len(legacy.calls), 1)

    async def test_short_calendar_confirmation_stays_in_calendar_context(self):
        router = FakeRouter(domain=AgentDomain.CALENDAR)
        calendar = FakeAgent("calendar")
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(router, calendar, legacy)

        await orchestrator.run(
            user_id="user-1",
            user_message="내일 오후 2시에 회의 잡아줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        router.domain = AgentDomain.GENERAL
        result = await orchestrator.run(
            user_id="user-1",
            user_message="응",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(result, {"agent": "calendar"})
        self.assertEqual(len(router.calls), 1)
        self.assertEqual(len(calendar.calls), 2)

    async def test_channel_is_part_of_the_conversation_key(self):
        router = FakeRouter(domain=AgentDomain.CALENDAR)
        calendar = FakeAgent("calendar")
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(router, calendar, legacy)

        await orchestrator.run(
            user_id="user-1",
            user_message="오늘 일정",
            access_token="token",
            conversation_id="same-id",
            channel=Channel.WEB_TAB,
        )
        await orchestrator.run(
            user_id="user-1",
            user_message="내일 일정",
            access_token="token",
            conversation_id="same-id",
            channel=Channel.TEAMS,
        )

        self.assertEqual(
            [call["thread_id"] for call in calendar.calls],
            ["WEB_TAB:same-id", "TEAMS:same-id"],
        )


if __name__ == "__main__":
    unittest.main()

