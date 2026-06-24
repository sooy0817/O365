from datetime import datetime, timedelta

from app.sales.sales_schema import SALES_COLUMN_MAPPING


DATE_KEYS = {
    "contract_due_date",
    "delivery_due_date",
    "payment_due_date",
    "bid_due_date",
    "proposal_due_date",
    "project_end_date",
}


def excel_serial_to_date(value):
    if value is None or value == "":
        return None

    if isinstance(value, str):
        return value

    try:
        return (datetime(1899, 12, 30) + timedelta(days=float(value))).date().isoformat()
    except Exception:
        return value


def normalize_sales_items(raw_items: list[dict], columns: list[dict]):
    field_to_display = {
        col["name"]: col["display_name"]
        for col in columns
    }

    normalized_items = []

    for item in raw_items:
        raw_fields = item.get("fields", {})
        sales_fields = {}

        for field_name, value in raw_fields.items():
            if field_name.startswith("@"):
                continue

            display_name = field_to_display.get(field_name)
            canonical_key = SALES_COLUMN_MAPPING.get(display_name)

            if not canonical_key:
                continue

            if canonical_key in DATE_KEYS:
                value = excel_serial_to_date(value)

            sales_fields[canonical_key] = value

        normalized_items.append(
            {
                "id": item.get("id"),
                "sales_fields": sales_fields,
                "raw_fields": raw_fields,
            }
        )

    return normalized_items
