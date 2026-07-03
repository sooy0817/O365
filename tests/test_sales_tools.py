import json
import importlib
import unittest
from unittest.mock import patch


class FakeSalesService:
    captured_query_kwargs = None

    def __init__(self, access_token: str):
        self.access_token = access_token

    def query_sales_projects(self, **kwargs):
        FakeSalesService.captured_query_kwargs = kwargs
        return {"count": 0, "projects": [], "filters": {}, "keyword": kwargs.get("keyword")}

    def get_expected_revenue(self, **kwargs):
        return {
            "project_count": 3,
            "expected_revenue": 250000000,
            "projects": [],
        }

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
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects")
            raw = await query_tool.ainvoke({"date_field": "bid_due_date", "within_days": 3, "top": 20})
            parsed = json.loads(raw) if isinstance(raw, str) else raw

        self.assertEqual(parsed["payload"]["type"], "sales_project_list")
        self.assertEqual(FakeSalesService.captured_query_kwargs["top"], 20)
        self.assertNotIn("top", {k: v for k, v in FakeSalesService.captured_query_kwargs.items() if v == 500 and k == "top"})

    async def test_query_sales_projects_tool_passes_installment_filters(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects")
            await query_tool.ainvoke({"installment_type": "advance", "uncollected_only": True})

        self.assertEqual(FakeSalesService.captured_query_kwargs["installment_type"], "advance")
        self.assertTrue(FakeSalesService.captured_query_kwargs["uncollected_only"])

    async def test_query_sales_projects_tool_does_not_cap_results_by_default(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects")
            await query_tool.ainvoke({"collection_status": "overdue"})

        self.assertIsNone(FakeSalesService.captured_query_kwargs["top"])

    async def test_query_sales_projects_tool_adds_uncollected_query_context(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(
                tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects"
            )
            raw = await query_tool.ainvoke(
                {"installment_type": "advance", "uncollected_only": True}
            )
            parsed = json.loads(raw) if isinstance(raw, str) else raw

        payload = parsed["payload"]
        self.assertEqual(payload["title"], "선금 미수 사업")
        self.assertEqual(
            payload["data"]["query_context"],
            {"installment_type": "advance", "uncollected_only": True},
        )

    async def test_query_sales_projects_tool_passes_sort_direction(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(
                tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects"
            )
            await query_tool.ainvoke(
                {"date_field": "contract_date", "sort_direction": "desc", "top": 5}
            )

        self.assertEqual(FakeSalesService.captured_query_kwargs["sort_direction"], "desc")

    async def test_query_sales_projects_tool_passes_sort_field(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(
                tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects"
            )
            await query_tool.ainvoke(
                {
                    "date_field": "proposal_due_date",
                    "sort_field": "business_amount",
                    "sort_direction": "desc",
                }
            )

        self.assertEqual(FakeSalesService.captured_query_kwargs["sort_field"], "business_amount")

    async def test_query_sales_projects_tool_preserves_display_and_highlight_fields(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            query_tool = next(
                tool for tool in tools if getattr(tool, "name", None) == "query_sales_projects"
            )
            raw = await query_tool.ainvoke(
                {
                    "display_fields": ["project_name", "customer_name", "contract_date"],
                    "highlight_fields": ["contract_date"],
                    "recommended_fields": ["proposal_due_date", "contract_due_date"],
                    "baseline_fields": ["project_name", "customer_name", "owner_name"],
                }
            )
            parsed = json.loads(raw) if isinstance(raw, str) else raw

        payload = parsed["payload"]["data"]
        self.assertEqual(FakeSalesService.captured_query_kwargs["display_fields"], ["project_name", "customer_name", "contract_date"])
        self.assertEqual(payload["projects"], [])
        self.assertEqual(payload["recommended_fields"], ["proposal_due_date", "contract_due_date"])
        self.assertEqual(payload["baseline_fields"], ["project_name", "customer_name", "owner_name"])

    async def test_resolve_sales_project_tool_returns_resolution_data(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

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

    async def test_expected_revenue_tool_includes_direct_answer(self):
        sales_tools = importlib.import_module("app.agent.tools.sales_tools")
        with patch.object(sales_tools, "SalesService", FakeSalesService):
            create_sales_tools = sales_tools.create_sales_tools

            tools = create_sales_tools("token")
            revenue_tool = next(
                tool for tool in tools if getattr(tool, "name", None) == "get_expected_revenue"
            )
            raw = await revenue_tool.ainvoke({"period": "this_month"})
            parsed = json.loads(raw) if isinstance(raw, str) else raw

        payload = parsed["payload"]
        answer = payload["data"]["answer"]
        self.assertEqual(payload["type"], "sales_amount_summary")
        self.assertEqual(answer["field"], "expected_revenue")
        self.assertEqual(answer["value"], 250000000)
        self.assertEqual(answer["formatted_value"], "250,000,000원")


if __name__ == "__main__":
    unittest.main()
