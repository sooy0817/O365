from typing import Any

from app.sales.sales_service import SUMMARY_METRIC_DEFINITIONS


SUMMARY_METRIC_LABELS = {
    "business_amount": "사업 금액",
    "advance_amount": "선금액",
    "interim_amount": "중도금액",
    "balance_amount": "잔금액",
    "uncollected_amount": "미수금",
    "expected_collection_amount": "예정 수금액",
    "overdue_amount": "연체 금액",
}


def _metric_id_from_payload_key(payload_key: str) -> str:
    if payload_key.startswith("total_"):
        return payload_key.removeprefix("total_")
    return payload_key


def _build_summary_composable_metrics() -> dict[str, dict[str, str]]:
    metrics: dict[str, dict[str, str]] = {}
    for payload_key, definition in SUMMARY_METRIC_DEFINITIONS.items():
        metric_id = _metric_id_from_payload_key(payload_key)
        metrics[metric_id] = {
            "payload_key": payload_key,
            "label": SUMMARY_METRIC_LABELS.get(metric_id, metric_id),
            "definition": definition,
        }
    return metrics


SUMMARY_COMPOSABLE_METRICS: dict[str, dict[str, str]] = _build_summary_composable_metrics()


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
            "Can provide the metrics declared by SalesService.SUMMARY_METRIC_DEFINITIONS."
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
