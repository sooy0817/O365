import unittest

from app.agent.contracts import Channel, PayloadType
from app.teams.teams_command_router import TeamsCommandRouter
from app.teams.teams_response_renderer import RENDERERS, render_teams_response


class FakeAgent:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def run(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class TeamsResponseRendererTests(unittest.TestCase):
    def test_every_payload_contract_has_a_renderer(self):
        self.assertEqual(
            set(RENDERERS),
            {payload_type.value for payload_type in PayloadType},
        )

    def test_calendar_list_becomes_readable_markdown(self):
        response = {
            "success": True,
            "payload": {
                "type": "calendar_list",
                "title": "오늘 일정",
                "data": {
                    "events": [
                        {
                            "title": "오전 회의",
                            "start": "2026-06-23 09:00",
                            "end": "2026-06-23 10:00",
                            "location": "회의실",
                            "webLink": "https://example.test/event",
                        }
                    ]
                },
            },
        }

        rendered = render_teams_response(response)

        self.assertIsInstance(rendered, str)
        self.assertIn("오늘 일정", rendered)
        self.assertIn("오전 회의", rendered)
        self.assertIn("2026-06-23 09:00", rendered)
        self.assertIn("[Outlook에서 보기]", rendered)

    def test_auth_response_keeps_login_link(self):
        rendered = render_teams_response(
            {
                "payload": {
                    "type": "auth_required",
                    "message": "로그인이 필요합니다.",
                    "data": {"login_url": "https://example.test/login"},
                }
            }
        )

        self.assertIn("로그인이 필요합니다.", rendered)
        self.assertIn("https://example.test/login", rendered)

    def test_todo_lists_notifications_and_lists_render_as_strings(self):
        payloads = [
            {
                "type": "todo_list",
                "data": {"tasks": [{"title": "보고서", "status": "notStarted"}]},
            },
            {
                "type": "notification_list",
                "data": {"rules": [{"title": "아침 알림", "send_time": "09:00"}]},
            },
            {
                "type": "teams_list",
                "data": {"teams": [{"display_name": "금융AI팀"}]},
            },
            {
                "type": "team_lists",
                "data": {"lists": [{"display_name": "영업자료"}]},
            },
            {
                "type": "list_items",
                "data": {"items": [{"fields": {"Title": "항목 A"}}]},
            },
        ]

        for payload in payloads:
            with self.subTest(payload_type=payload["type"]):
                rendered = render_teams_response({"payload": payload})
                self.assertIsInstance(rendered, str)
                self.assertNotIn("{'type':", rendered)

    def test_string_response_is_unchanged(self):
        self.assertEqual(render_teams_response("안녕하세요"), "안녕하세요")


    def test_sales_project_list_prefers_display_fields_and_highlights_requested_date(self):
        rendered = render_teams_response(
            {
                "payload": {
                    "type": "sales_project_list",
                    "title": "?? ?? ??",
                    "message": "?? ?? ?? 5????.",
                    "data": {
                        "count": 1,
                        "projects": [
                            {
                                "project_name": "??????? ??? ??",
                                "customer_name": "???????",
                                "owner_name": "Hidden Owner",
                                "contract_date": "2026-06-24",
                                "contract_status": "??",
                                "display_fields": [
                                    "project_name",
                                    "customer_name",
                                    "contract_date",
                                ],
                                "highlight_fields": ["contract_date"],
                            }
                        ],
                    },
                }
            }
        )

        self.assertIn("2026-06-24", rendered)
        self.assertIn("**???: 2026-06-24**", rendered)
        self.assertNotIn("Hidden Owner", rendered)

    def test_sales_project_list_uses_payload_display_fields_for_project_cards(self):
        rendered = render_teams_response(
            {
                "payload": {
                    "type": "sales_project_list",
                    "title": "Project list",
                    "data": {
                        "count": 1,
                        "display_fields": [
                            "project_name",
                            "customer_name",
                            "business_amount",
                        ],
                        "highlight_fields": ["business_amount"],
                        "projects": [
                            {
                                "project_name": "Proposal project",
                                "customer_name": "Customer A",
                                "owner_name": "Owner should be hidden",
                                "business_amount": 120000000,
                            }
                        ],
                    },
                }
            }
        )

        self.assertIn("Proposal project", rendered)
        self.assertIn("Customer A", rendered)
        self.assertIn("120,000,000", rendered)
        self.assertIn("**", rendered)
        self.assertNotIn("Owner should be hidden", rendered)


class TeamsCommandRouterTests(unittest.IsolatedAsyncioTestCase):
    async def test_bot_channel_renders_agent_json_to_string(self):
        agent = FakeAgent(
            {
                "success": True,
                "payload": {
                    "type": "text",
                    "message": "처리했습니다.",
                    "data": {},
                },
            }
        )
        router = TeamsCommandRouter(agent=agent)

        result = await router.handle_message(
            user_id="user-1",
            text="안녕",
            access_token="token",
            conversation_id="conversation-1",
        )

        self.assertEqual(result, "처리했습니다.")
        self.assertEqual(agent.calls[0]["channel"], Channel.TEAMS)
        self.assertEqual(agent.calls[0]["conversation_id"], "conversation-1")


if __name__ == "__main__":
    unittest.main()
