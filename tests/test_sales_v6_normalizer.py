from app.sales.sales_normalizer import normalize_sales_date, normalize_sales_items
from app.sales.sales_schema import SALES_REQUIRED_COLUMNS


def test_v6_schema_contains_all_business_columns():
    assert len(SALES_REQUIRED_COLUMNS) == 30
    assert "사업ID" in SALES_REQUIRED_COLUMNS
    assert "중도금수금일" in SALES_REQUIRED_COLUMNS
    assert "검수상태" in SALES_REQUIRED_COLUMNS


def test_normalize_sales_date_supports_sharepoint_iso_and_excel_serial():
    assert normalize_sales_date("2026-04-20T15:00:00Z") == "2026-04-21"
    assert normalize_sales_date(46136.0) == "2026-04-24"
    assert normalize_sales_date(0) is None


def test_normalize_v6_item():
    columns = [
        {"name": "LinkTitle", "display_name": "사업ID"},
        {"name": "field_1", "display_name": "사업명"},
        {"name": "field_15", "display_name": "사업금액"},
        {"name": "field_17", "display_name": "선금비율"},
        {"name": "field_20", "display_name": "선금예정일"},
    ]
    items = [
        {
            "id": "1",
            "fields": {
                "LinkTitle": "PRJ-2026-0001",
                "field_1": "테스트 사업",
                "field_15": 50_000_000,
                "field_17": 30,
                "field_20": 46136.0,
            },
        }
    ]

    project = normalize_sales_items(items, columns)[0]["sales_fields"]

    assert project == {
        "project_id": "PRJ-2026-0001",
        "project_name": "테스트 사업",
        "business_amount": 50_000_000.0,
        "advance_rate": 30.0,
        "advance_due_date": "2026-04-24",
    }
