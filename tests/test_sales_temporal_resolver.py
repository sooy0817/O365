from datetime import date

from app.agent.domains.sales.execution_plan import (
    SalesExecutionIntent,
    SalesExecutionPlan,
    SalesPlanStatus,
    SalesResponseMode,
    SalesToolName,
)
from app.agent.domains.sales.execution_validator import SalesExecutionValidator
from app.agent.domains.sales.graph import SalesGraphRunner
from app.agent.domains.sales.temporal_resolver import SalesTemporalResolver
from app.sales.sales_service import SalesService


def test_resolver_normalizes_this_month_to_executable_range():
    resolved = SalesTemporalResolver().resolve({"period": "this_month"})

    assert resolved == {
        "period": "this_month",
        "date_from": "2026-06-01",
        "date_to": "2026-06-30",
        "period_label": "이번 달",
    }


def test_resolver_normalizes_explicit_year_month_label():
    resolved = SalesTemporalResolver().resolve({"period": "2026년 8월"})

    assert resolved["date_from"] == "2026-08-01"
    assert resolved["date_to"] == "2026-08-31"
    assert resolved["period_label"] == "2026년 8월"


def test_resolver_normalizes_this_week_friday_until():
    resolver = SalesTemporalResolver()
    resolver._today = lambda: date(2026, 7, 2)

    resolved = resolver.resolve({"raw_expression": "이번주 금요일까지 마감"})

    assert resolved["date_to"] == "2026-07-03"
    assert "date_from" not in resolved
    assert resolved["period_label"] == "~2026-07-03"


def test_resolver_normalizes_unanchored_weekday_to_upcoming_day():
    resolver = SalesTemporalResolver()
    resolver._today = lambda: date(2026, 7, 2)

    resolved = resolver.resolve({"raw_expression": "금요일 마감"})

    assert resolved["date_from"] == "2026-07-03"
    assert resolved["date_to"] == "2026-07-03"


def test_resolver_does_not_treat_business_words_as_weekdays():
    resolver = SalesTemporalResolver()
    resolver._today = lambda: date(2026, 7, 2)

    resolved = resolver.resolve({"raw_expression": "선금 못받은 사업"})

    assert resolved == {"raw_expression": "선금 못받은 사업"}


def test_validator_preserves_metric_and_resolved_temporal_arguments():
    plan = SalesExecutionPlan(
        status=SalesPlanStatus.READY,
        tool_name=SalesToolName.SUMMARY,
        intent=SalesExecutionIntent.SUMMARY,
        response_mode=SalesResponseMode.SUMMARY,
        arguments={
            "period": "this_month",
            "date_from": "2026-06-01",
            "date_to": "2026-06-30",
            "period_label": "이번 달",
            "aggregation": "sum",
            "metric": "collection_amount",
            "date_basis": "collection_due",
        },
    )

    validated = SalesExecutionValidator().validate(plan)

    assert validated.arguments == {
        "date_from": "2026-06-01",
        "date_to": "2026-06-30",
        "period_label": "이번 달",
        "aggregation": "sum",
        "metric": "collection_amount",
        "date_basis": "collection_due",
    }


def test_contract_due_project_list_keeps_date_field():
    frame = {
        "intent": "project_list",
        "response_mode": "list",
        "filters": {},
        "temporal_scope": SalesTemporalResolver().resolve(
            {"period": "this_month", "date_field": "contract_due_date"}
        ),
    }

    plan = SalesGraphRunner._execution_plan_from_semantic_frame(frame)
    validated = SalesExecutionValidator().validate(plan)

    assert validated.tool_name == SalesToolName.QUERY
    assert validated.intent == SalesExecutionIntent.PROJECT_LIST
    assert validated.arguments["date_field"] == "contract_due_date"
    assert validated.arguments["date_from"] == "2026-06-01"
    assert validated.arguments["date_to"] == "2026-06-30"
    assert validated.arguments["period_label"] == "이번 달"


def test_collection_amount_summary_uses_collection_due_projects():
    service = SalesService.__new__(SalesService)
    service.get_collection_due_projects = lambda **kwargs: {
        "projects": [
            {
                "sales_stage": "계약",
                "business_amount": 100,
                "uncollected_amount": 50,
                "contract_status": "진행",
                "collection_status": "예정",
                "inspection_status": "미정",
            }
        ],
        "total_expected_collection_amount": 12345,
        "count": 1,
    }

    result = SalesService.get_sales_summary(
        service,
        hostname="host",
        site_path="site",
        list_name="list",
        date_from="2026-06-01",
        date_to="2026-06-30",
        period_label="이번 달",
        aggregation="sum",
        metric="collection_amount",
        date_basis="collection_due",
    )

    assert result["total_projects"] == 1
    assert result["total_business_amount"] == 100
    assert result["metric_summary"]["period_label"] == "이번 달"
    assert result["metric_summary"]["value"] == 12345
    assert result["metric_summary"]["count"] == 1


def test_expected_collection_amount_summary_uses_collection_due_projects():
    service = SalesService.__new__(SalesService)
    service.get_collection_due_projects = lambda **kwargs: {
        "projects": [
            {
                "sales_stage": "怨꾩빟",
                "business_amount": 100,
                "uncollected_amount": 50,
                "contract_status": "吏꾪뻾",
                "collection_status": "?덉젙",
                "inspection_status": "誘몄젙",
            }
        ],
        "total_expected_collection_amount": 12345,
        "count": 1,
    }

    result = SalesService.get_sales_summary(
        service,
        hostname="host",
        site_path="site",
        list_name="list",
        date_from="2026-07-01",
        date_to="2026-07-31",
        period_label="2026-07-01부터 2026-07-31까지",
        aggregation="sum",
        metric="expected_collection_amount",
        date_basis="collection_due",
    )

    assert result["total_projects"] == 1
    assert result["filters"]["date_from"] == "2026-07-01"
    assert result["filters"]["date_to"] == "2026-07-31"
    assert result["filters"]["date_basis"] == "collection_due"
    assert result["metric_summary"]["metric"] == "collection_amount"
    assert result["metric_summary"]["value"] == 12345
    assert result["metric_summary"]["count"] == 1
