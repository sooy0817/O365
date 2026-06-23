import unittest

from app.agent.contracts import AgentDomain
from app.agent.routing.follow_up import is_calendar_follow_up
from app.agent.routing.router_prompt import build_router_prompt


class RouterPromptTests(unittest.TestCase):
    def test_prompt_contains_all_supported_domains(self):
        prompt = build_router_prompt()

        for domain in AgentDomain:
            self.assertIn(domain.value, prompt)

    def test_completed_calendar_is_explicitly_calendar(self):
        prompt = build_router_prompt(active_domain=AgentDomain.TODO)

        self.assertIn('"완료된 일정", "미완료 일정"은 TODO가 아니라 CALENDAR', prompt)
        self.assertIn("현재 활성 도메인: TODO", prompt)

    def test_calendar_confirmation_normalizes_punctuation(self):
        self.assertTrue(is_calendar_follow_up("응, 진행해줘"))
        self.assertTrue(is_calendar_follow_up("  그래. 진행해!  "))
        self.assertFalse(is_calendar_follow_up("응, 오늘 할 일 보여줘"))


if __name__ == "__main__":
    unittest.main()
