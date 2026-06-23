import unittest
from datetime import datetime, timedelta, timezone

from app.agent.contracts import (
    AgentDomain,
    Channel,
    ConfirmationDecision,
    ConfirmationResolution,
    PendingAction,
    RouteDecision,
)
from app.agent.orchestrator import O365Orchestrator
from app.agent.pending_action_store import PendingActionStore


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


class FakeConfirmationResolver:
    def __init__(self, *decisions):
        self.decisions = list(decisions)
        self.calls = []

    async def resolve(self, user_message, pending_action):
        self.calls.append(
            {"user_message": user_message, "pending_action": pending_action}
        )
        decision = self.decisions.pop(0)
        return ConfirmationResolution(
            decision=decision,
            confidence=1.0,
            reason="test",
        )


class OrchestratorTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_confirmation_is_not_executed(self):
        now = datetime.now(timezone.utc)
        store = PendingActionStore()
        store.put(
            "WEB_TAB:conversation-1",
            PendingAction(
                action_id="expired-action",
                domain=AgentDomain.CALENDAR,
                action="create_calendar_event",
                arguments={"title": "회의", "start": "2026-06-24 14:00"},
                created_at=now - timedelta(minutes=20),
                expires_at=now - timedelta(minutes=10),
            ),
        )
        calendar = FakeAgent("calendar")
        orchestrator = O365Orchestrator(
            FakeRouter(),
            calendar,
            FakeAgent("legacy"),
            pending_action_store=store,
        )

        result = await orchestrator.run(
            user_id="user-1",
            user_message="진행해줘",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(result["error"], "pending_action_expired")
        self.assertEqual(len(calendar.executions), 0)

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

    async def test_todo_requests_use_todo_agent(self):
        router = FakeRouter(domain=AgentDomain.TODO)
        calendar = FakeAgent("calendar")
        todo = FakeAgent("todo")
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(
            router, calendar, legacy, todo_agent=todo
        )

        result = await orchestrator.run(
            user_id="user-1",
            user_message="오늘 할 일 알려줘",
            access_token="token",
            conversation_id="conversation-1",
            channel=Channel.WEB_TAB,
        )

        self.assertEqual(result, {"agent": "todo"})
        self.assertEqual(len(calendar.calls), 0)
        self.assertEqual(len(todo.calls), 1)
        self.assertEqual(len(legacy.calls), 0)

    async def test_todo_completion_requires_confirmation_and_executes_once(self):
        prepared = {
            "success": True,
            "payload": {
                "type": "todo_confirm_required",
                "title": "To Do 완료 확인",
                "data": {
                    "task": {"title": "보고서", "list_id": "list-1", "task_id": "task-1"},
                    "pending_action": {
                        "action": "complete_todo",
                        "arguments": {"list_id": "list-1", "task_id": "task-1"},
                    },
                },
            },
        }
        completed = {
            "success": True,
            "payload": {"type": "todo_completed", "data": {"result": {}}},
        }
        router = FakeRouter(domain=AgentDomain.TODO)
        todo = FakeAgent("todo", response=prepared, execution_response=completed)
        todo.execution_tool_names = {"complete_todo"}
        resolver = FakeConfirmationResolver(ConfirmationDecision.APPROVE)
        orchestrator = O365Orchestrator(
            router,
            FakeAgent("calendar"),
            FakeAgent("legacy"),
            confirmation_resolver=resolver,
            todo_agent=todo,
        )

        confirmation = await orchestrator.run(
            user_id="user-1",
            user_message="1번 완료해줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        result = await orchestrator.run(
            user_id="user-1",
            user_message="좋아, 완료 처리해줘",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(confirmation["payload"]["type"], "todo_confirm_required")
        self.assertIn("action_id", confirmation["payload"]["data"]["pending_action"])
        self.assertEqual(result["payload"]["type"], "todo_completed")
        self.assertEqual(len(todo.executions), 1)
        self.assertEqual(todo.executions[0]["pending_action"].action, "complete_todo")

    async def test_lists_follow_up_keeps_same_agent_thread(self):
        router = FakeRouter(domain=AgentDomain.LISTS)
        lists = FakeAgent("lists")
        orchestrator = O365Orchestrator(
            router,
            FakeAgent("calendar"),
            FakeAgent("general"),
            lists_agent=lists,
        )

        await orchestrator.run(
            user_id="user-1",
            user_message="참여 중인 팀 보여줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        await orchestrator.run(
            user_id="user-1",
            user_message="1번 팀의 Lists 보여줘",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(len(lists.calls), 2)
        self.assertEqual(
            {call["thread_id"] for call in lists.calls},
            {"WEB_TAB:conversation-1"},
        )

    async def test_notification_creation_requires_confirmation(self):
        prepared = {
            "success": True,
            "payload": {
                "type": "notification_confirm_required",
                "data": {
                    "rule": {"send_time": "09:00"},
                    "pending_action": {
                        "action": "create_notification_rule",
                        "arguments": {
                            "rule_type": "TODAY_SCHEDULE_SUMMARY",
                            "title": "일정 요약",
                            "send_time": "09:00",
                            "days_of_week": "MON,TUE,WED,THU,FRI",
                            "channel": "TEAMS",
                        },
                    },
                },
            },
        }
        created = {
            "success": True,
            "payload": {"type": "notification_created", "data": {"rule": {}}},
        }
        notification = FakeAgent(
            "notification", response=prepared, execution_response=created
        )
        notification.execution_tool_names = {"create_notification_rule"}
        orchestrator = O365Orchestrator(
            FakeRouter(domain=AgentDomain.NOTIFICATION),
            FakeAgent("calendar"),
            FakeAgent("general"),
            notification_agent=notification,
            confirmation_resolver=FakeConfirmationResolver(
                ConfirmationDecision.APPROVE
            ),
        )

        confirmation = await orchestrator.run(
            user_id="user-1",
            user_message="평일 오전 9시에 일정 요약 알림 만들어줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        result = await orchestrator.run(
            user_id="user-1",
            user_message="그대로 생성해줘",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(
            confirmation["payload"]["type"], "notification_confirm_required"
        )
        self.assertEqual(result["payload"]["type"], "notification_created")
        self.assertEqual(len(notification.executions), 1)

    async def test_router_failure_does_not_dispatch_any_agent(self):
        router = FakeRouter(error=RuntimeError("router unavailable"))
        calendar = FakeAgent("calendar")
        legacy = FakeAgent("legacy")
        orchestrator = O365Orchestrator(router, calendar, legacy)

        result = await orchestrator.run(
            user_id="user-1",
            user_message="오늘 일정 알려줘",
            access_token="token",
        )

        self.assertEqual(result["payload"]["type"], "error")
        self.assertEqual(result["error"], "router unavailable")
        self.assertEqual(len(legacy.calls), 0)

    async def test_natural_follow_up_without_pending_action_uses_router(self):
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

        self.assertEqual(result, {"agent": "legacy"})
        self.assertEqual(len(router.calls), 2)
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
        resolver = FakeConfirmationResolver(ConfirmationDecision.APPROVE)
        orchestrator = O365Orchestrator(
            router,
            calendar,
            legacy,
            confirmation_resolver=resolver,
        )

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
        self.assertEqual(len(calendar.executions), 1)
        self.assertEqual(len(resolver.calls), 1)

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
        resolver = FakeConfirmationResolver(ConfirmationDecision.REJECT)
        orchestrator = O365Orchestrator(
            router,
            calendar,
            FakeAgent("legacy"),
            confirmation_resolver=resolver,
        )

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
        self.assertEqual(len(resolver.calls), 1)

    async def test_unknown_confirmation_is_routed_as_a_new_request(self):
        check_response = {
            "success": True,
            "payload": {
                "type": "calendar_conflict",
                "data": {
                    "status": "AVAILABLE",
                    "event": {
                        "title": "회의",
                        "start": "2026-06-24 14:00",
                        "end": "2026-06-24 15:00",
                    },
                },
            },
        }
        router = FakeRouter(domain=AgentDomain.CALENDAR)
        calendar = FakeAgent("calendar", response=check_response)
        legacy = FakeAgent("legacy")
        todo = FakeAgent("todo")
        resolver = FakeConfirmationResolver(ConfirmationDecision.UNKNOWN)
        orchestrator = O365Orchestrator(
            router,
            calendar,
            legacy,
            confirmation_resolver=resolver,
            todo_agent=todo,
        )

        await orchestrator.run(
            user_id="user-1",
            user_message="내일 회의 잡아줘",
            access_token="token",
            conversation_id="conversation-1",
        )
        router.domain = AgentDomain.TODO
        result = await orchestrator.run(
            user_id="user-1",
            user_message="응, 그리고 오늘 할 일 보여줘",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(result, {"agent": "todo"})
        self.assertEqual(len(calendar.executions), 0)
        self.assertEqual(len(resolver.calls), 1)
        self.assertEqual(len(router.calls), 2)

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
