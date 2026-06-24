import os
import unittest
from unittest.mock import patch

from app.observability.langfuse_tracing import (
    anonymize_identifier,
    get_langchain_config,
    get_langfuse_settings,
    sanitize,
    trace_request,
    trace_step,
)


class LangfuseTracingTests(unittest.TestCase):
    def test_disabled_without_environment_flag(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = get_langfuse_settings()
            self.assertFalse(settings.enabled)
            self.assertFalse(settings.configured)
            self.assertEqual(get_langchain_config(), {})

    def test_enabled_flag_still_requires_credentials(self):
        with patch.dict(os.environ, {"LANGFUSE_ENABLED": "true"}, clear=True):
            settings = get_langfuse_settings()
            self.assertTrue(settings.enabled)
            self.assertFalse(settings.configured)

            with trace_request(
                name="test",
                user_id="user",
                session_id="session",
                input_data={"message": "hello"},
            ) as trace:
                trace.update(output={"ok": True})
                trace.event("planner", tool="get_sales_summary")

            with trace_step(
                name="sales-plan",
                input_data={"message": "hello"},
                metadata={"component": "sales-planner"},
            ) as step:
                step.update(output={"tool_name": "get_sales_summary"})

    def test_sensitive_values_are_redacted(self):
        value = sanitize(
            {
                "access_token": "secret-token",
                "message": "mail me at person@example.com",
                "nested": {"link_code": "link-secret"},
            }
        )

        self.assertEqual(value["access_token"], "[REDACTED]")
        self.assertEqual(value["nested"]["link_code"], "[REDACTED]")
        self.assertEqual(value["message"], "mail me at [EMAIL]")

    def test_identifier_is_stable_and_not_raw(self):
        with patch.dict(os.environ, {"LANGFUSE_ID_SALT": "test-salt"}):
            first = anonymize_identifier("user@example.com")
            second = anonymize_identifier("user@example.com")

        self.assertEqual(first, second)
        self.assertNotIn("user", first)
        self.assertEqual(len(first), 16)


if __name__ == "__main__":
    unittest.main()

