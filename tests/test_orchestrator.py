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
    def __init__(self, name, response=None, execution_response=None):
        self.name = name
        self.response = response
        self.execution_response = execution_response
        self.calls = []
        self.executions = []

    async def run(self, **kwargs):
        self.calls.append(kwargs)
        return self.response or {"agent": self.name}

    async def execute_pending_action(self, **kwargs):
        self.executions.append(kwargs)
        return self.execution_response or {"agent": f"{self.name}-executed"}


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

    async def test_short_calendar_confirmation_without_pending_action_is_safe(self):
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

        self.assertEqual(result["payload"]["type"], "text")
        self.assertIn("승인 대기", result["payload"]["message"])
        self.assertEqual(len(router.calls), 1)
        self.assertEqual(len(calendar.calls), 1)

    async def test_calendar_confirmation_is_stored_and_executed_once(self):
        check_response = {
            "success": True,
            "payload": {
                "type": "calendar_conflict",
                "title": "일정 충돌 확인",
                "data": {
                    "status": "AVAILABLE",
                    "event": {
                        "title": "프로젝트 회의",
                        "start": "2026-06-24 14:00",
                        "end": "2026-06-24 15:00",
                        "description": "",
                        "attendees": [],
                    },
                    "conflicts": [],
                },
            },
        }
        created_response = {
            "success": True,
            "payload": {
                "type": "calendar_event_created",
                "title": "일정 생성 완료",
                "data": {"event": {"title": "프로젝트 회의"}},
            },
        }
        router = FakeRouter(domain=AgentDomain.CALENDAR)
        calendar = FakeAgent(
            "calendar",
            response=check_response,
            execution_response=created_response,
        )
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(router, calendar, legacy)

        confirmation = await orchestrator.run(
            user_id="user-1",
            user_message="내일 오후 2시에 프로젝트 회의 잡아줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        created = await orchestrator.run(
            user_id="user-1",
            user_message="응, 진행해줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        duplicate = await orchestrator.run(
            user_id="user-1",
            user_message="응",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(
            confirmation["payload"]["type"],
            "calendar_create_confirm_required",
        )
        self.assertIn("pending_action", confirmation["payload"]["data"])
        self.assertEqual(created["payload"]["type"], "calendar_event_created")
        self.assertEqual(len(calendar.executions), 1)
        self.assertEqual(
            calendar.executions[0]["pending_action"].action,
            "create_calendar_event",
        )
        self.assertIn("승인 대기", duplicate["payload"]["message"])
        self.assertEqual(len(calendar.executions), 1)

    async def test_calendar_confirmation_can_be_cancelled(self):
        check_response = {
            "success": True,
            "payload": {
                "type": "calendar_conflict",
                "data": {
                    "status": "CONFLICT",
                    "event": {
                        "title": "충돌 회의",
                        "start": "2026-06-24 14:00",
                        "end": "2026-06-24 15:00",
                    },
                    "conflicts": [{"title": "기존 회의"}],
                },
            },
        }
        router = FakeRouter(domain=AgentDomain.CALENDAR)
        calendar = FakeAgent("calendar", response=check_response)
        orchestrator = O365Orchestrator(router, calendar, FakeAgent("legacy"))

        confirmation = await orchestrator.run(
            user_id="user-1",
            user_message="회의 잡아줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        cancelled = await orchestrator.run(
            user_id="user-1",
            user_message="아니, 취소해줘",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(confirmation["payload"]["type"], "calendar_conflict")
        self.assertIn("취소", cancelled["payload"]["message"])
        self.assertEqual(len(calendar.executions), 0)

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
