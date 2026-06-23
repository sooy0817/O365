import json
import io
import unittest
import zipfile
from unittest.mock import Mock, patch

from app.agent.domains.lists.prompt import build_lists_prompt
from app.agent.domains.notification.prompt import build_notification_prompt
from app.agent.domains.todo.prompt import build_todo_prompt
from app.agent.tools.notification_tools import (
    create_notification_tools,
    normalize_days_of_week,
    normalize_send_time,
)
from app.agent.tools.todo_tools import create_todo_tools
from app.document.document_service import DocumentService


class DomainPromptTests(unittest.TestCase):
    def test_todo_prompt_separates_completed_events(self):
        prompt = build_todo_prompt()
        self.assertIn("완료된 일정", prompt)
        self.assertIn("Calendar", prompt)
        self.assertIn("prepare_complete_todo", prompt)

    def test_lists_prompt_keeps_step_context_and_document_boundary(self):
        prompt = build_lists_prompt()
        self.assertIn("get_joined_teams", prompt)
        self.assertIn("get_team_lists", prompt)
        self.assertIn("get_list_items", prompt)
        self.assertIn("DOCUMENT", prompt)

    def test_notification_prompt_defines_time_and_weekday_mapping(self):
        prompt = build_notification_prompt()
        self.assertIn("오후 1시는 13:00", prompt)
        self.assertIn("MON,TUE,WED,THU,FRI", prompt)
        self.assertIn("prepare_create_notification_rule", prompt)


class NotificationParsingTests(unittest.TestCase):
    def test_time_is_normalized_and_validated(self):
        self.assertEqual(normalize_send_time("9:5"), "09:05")
        self.assertEqual(normalize_send_time("13:00"), "13:00")
        with self.assertRaises(ValueError):
            normalize_send_time("25:00")

    def test_weekdays_are_normalized_in_week_order(self):
        self.assertEqual(
            normalize_days_of_week("fri,mon,wed,mon"),
            "MON,WED,FRI",
        )
        self.assertIsNone(normalize_days_of_week(None))
        with self.assertRaises(ValueError):
            normalize_days_of_week("MON,FUNDAY")


class PreparationToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_todo_completion_preparation_does_not_execute_write(self):
        tool = create_todo_tools("user", "token")["prepare_complete_todo"]
        raw = await tool.ainvoke(
            {"list_id": "list-id", "task_id": "task-id", "title": "보고서"}
        )
        payload = json.loads(raw)["payload"]
        self.assertEqual(payload["type"], "todo_confirm_required")
        self.assertEqual(
            payload["data"]["pending_action"]["action"], "complete_todo"
        )

    async def test_notification_preparation_normalizes_time_and_days(self):
        tool = create_notification_tools("user")["prepare_create_notification_rule"]
        raw = await tool.ainvoke(
            {
                "rule_type": "TODAY_SCHEDULE_SUMMARY",
                "title": "일정 요약",
                "send_time": "9:5",
                "days_of_week": "FRI,MON,WED",
            }
        )
        data = json.loads(raw)["payload"]["data"]
        self.assertEqual(data["rule"]["send_time"], "09:05")
        self.assertEqual(data["rule"]["days_of_week"], "MON,WED,FRI")


class DocumentServiceTests(unittest.TestCase):
    @patch("app.document.document_service.requests.post")
    def test_search_documents_returns_safe_metadata(self, post):
        response = Mock(status_code=200)
        response.json.return_value = {
            "value": [
                {
                    "hitsContainers": [
                        {
                            "hits": [
                                {
                                    "summary": "프로젝트 요약",
                                    "resource": {
                                        "id": "item-1",
                                        "name": "계획.docx",
                                        "webUrl": "https://example.test/doc",
                                        "parentReference": {"driveId": "drive-1"},
                                        "file": {
                                            "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                                        },
                                    },
                                }
                            ]
                        }
                    ]
                }
            ]
        }
        post.return_value = response

        results = DocumentService("token").search_documents("프로젝트", top=5)

        self.assertEqual(results[0]["drive_id"], "drive-1")
        self.assertEqual(results[0]["id"], "item-1")
        self.assertTrue(post.call_args.args[0].endswith("/search/query"))

    def test_docx_text_is_extracted_without_external_parser(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>첫 문단</w:t></w:r></w:p><w:p><w:r><w:t>둘째 문단</w:t></w:r></w:p></w:body></w:document>',
            )

        text = DocumentService._extract_text(
            buffer.getvalue(),
            "문서.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

        self.assertEqual(text, "첫 문단\n둘째 문단")


if __name__ == "__main__":
    unittest.main()
