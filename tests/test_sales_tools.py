import json
import unittest
from unittest.mock import patch


class FakeSalesService:
    captured_query_kwargs = None

    def __init__(self, access_token: str):
        self.access_token = access_token

    def query_sales_projects(self, **kwargs):
        FakeSalesService.captured_query_kwargs = kwargs
        return {"count": 0, "projects": [], "filters": {}, "keyword": kwargs.get("keyword")}

    def resolve_sales_project(self, **kwargs):
        return {
            "status": "matched",
            "match_type": "exact",
            "query": kwargs.get("project_name"),
            "requested_fields": kwargs.get("requested_fields") or [],
            "project": {"project_id": "SALES-1", "project_name": kwargs.get("project_name")},
            "candidates": [],
        }


class SalesToolsTests(unittest.IsolatedAsyncioTestCase):
    async def test_query_sales_projects_tool_passes_single_top_argument(self):
        with patch("app.agent.tools.sales_tools.SalesService", FakeSalesService):
            from app.agent.tools.sales_tools import create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects")
            raw = await query_tool.ainvoke({"date_field": "bid_due_date", "within_days": 3, "top": 20})
            parsed = json.loads(raw) if isinstance(raw, str) else raw

        self.assertEqual(parsed["payload"]["type"], "sales_project_list")
        self.assertEqual(FakeSalesService.captured_query_kwargs["top"], 20)
        self.assertNotIn("top", {k: v for k, v in FakeSalesService.captured_query_kwargs.items() if v == 500 and k == "top"})

    async def test_query_sales_projects_tool_passes_installment_filters(self):
        with patch("app.agent.tools.sales_tools.SalesService", FakeSalesService):
            from app.agent.tools.sales_tools import create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects")
            await query_tool.ainvoke({"installment_type": "advance", "uncollected_only": True})

        self.assertEqual(FakeSalesService.captured_query_kwargs["installment_type"], "advance")
        self.assertTrue(FakeSalesService.captured_query_kwargs["uncollected_only"])

    async def test_resolve_sales_project_tool_returns_resolution_data(self):
        with patch("app.agent.tools.sales_tools.SalesService", FakeSalesService):
            from app.agent.tools.sales_tools import create_sales_tools

            tools = create_sales_tools("token")
            lookup_tool = next(
                tool for tool in tools if getattr(tool, "name", None) == "resolve_sales_project"
            )
            raw = await lookup_tool.ainvoke(
                {
                    "project_name": "서울시설공단 유지보수사업",
                    "requested_fields": ["business_amount"],
                }
            )
            parsed = json.loads(raw) if isinstance(raw, str) else raw

        self.assertEqual(parsed["status"], "matched")
        self.assertEqual(parsed["requested_fields"], ["business_amount"])


if __name__ == "__main__":
    unittest.main()
