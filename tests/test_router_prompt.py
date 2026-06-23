import unittest

from app.agent.contracts import AgentDomain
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

    def test_lists_and_document_boundary_is_explicit(self):
        prompt = build_router_prompt(active_domain=AgentDomain.LISTS)
        self.assertIn("행, 항목, 컬럼 조회는 LISTS", prompt)
        self.assertIn("문서 본문을 요약·비교·분석하는 요청은 DOCUMENT", prompt)

if __name__ == "__main__":
    unittest.main()
