from typing import Any


SUMMARY_COMPOSABLE_METRICS: dict[str, dict[str, str]] = {
    "expected_collection_amount": {
        "payload_key": "total_expected_collection_amount",
        "label": "예정 수금액",
        "definition": (
            "Unpaid installment amount whose due_date falls within the requested temporal scope. "
            "If no temporal scope is provided, includes all unpaid scheduled installments with a due date."
        ),
    },
    "uncollected_amount": {
        "payload_key": "total_uncollected_amount",
        "label": "미수금",
        "definition": "All unpaid installment amounts across filtered projects, regardless of due date.",
    },
    "overdue_amount": {
        "payload_key": "total_overdue_amount",
        "label": "연체 금액",
        "definition": "Unpaid installment amount whose due_date is before today.",
    },
    "business_amount": {
        "payload_key": "total_business_amount",
        "label": "사업 금액",
        "definition": "Sum of business_amount across filtered projects.",
    },
}


SALES_CAPABILITY_REGISTRY: list[dict[str, Any]] = [
    {
        "id": "sales_summary",
        "tool_name": "get_sales_summary",
        "category": "summary",
        "supports_filters": True,
        "supports_temporal_scope": True,
        "supports_composition": True,
        "composition_strategy": "summary_payload_compose",
        "provides_metrics": sorted(SUMMARY_COMPOSABLE_METRICS.keys()),
        "description": (
            "Aggregated sales summary over a filtered scope. "
            "Can provide business amount, expected collection amount, uncollected amount, and overdue amount."
        ),
    },
    {
        "id": "sales_project_list",
        "tool_name": "query_sales_projects",
        "category": "project_list",
        "supports_filters": True,
        "supports_temporal_scope": True,
        "supports_composition": False,
        "description": "Lists projects matching filters and date scope.",
    },
    {
        "id": "sales_project_detail",
        "tool_name": "resolve_sales_project",
        "category": "project_detail",
        "supports_filters": False,
        "supports_temporal_scope": False,
        "supports_composition": False,
        "description": "Resolves a specific project and returns requested fields.",
    },
]


def build_sales_capability_context() -> dict[str, Any]:
    return {
        "capabilities": SALES_CAPABILITY_REGISTRY,
        "summary_composable_metrics": SUMMARY_COMPOSABLE_METRICS,
        "supported_composite_operators": ["sum", "difference", "ratio", "compare"],
    }
