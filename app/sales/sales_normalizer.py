from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.sales.sales_schema import SALES_COLUMN_MAPPING


KST = ZoneInfo("Asia/Seoul")

DATE_KEYS = {
    "bid_due_date",
    "proposal_due_date",
    "contract_due_date",
    "contract_date",
    "start_due_date",
    "project_end_date",
    "advance_due_date",
    "advance_collected_date",
    "interim_due_date",
    "interim_collected_date",
    "balance_due_date",
    "balance_collected_date",
    "tax_invoice_date",
}

NUMBER_KEYS = {
    "business_amount",
    "advance_rate",
    "interim_rate",
    "balance_rate",
}


def normalize_sales_date(value):
    if value is None or value == "":
        return None

    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(KST)
        return value.date().isoformat()

    if isinstance(value, date):
        return value.isoformat()

    if isinstance(value, (int, float)):
        try:
            serial = float(value)
            if serial == 0:
                return None
            return (datetime(1899, 12, 30) + timedelta(days=serial)).date().isoformat()
        except (TypeError, ValueError, OverflowError):
            return value

    text = str(value).strip()
    if not text:
        return None

    try:
        serial = float(text)
        if serial == 0:
            return None
        return (datetime(1899, 12, 30) + timedelta(days=serial)).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        pass

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(KST)
        return parsed.date().isoformat()
    except ValueError:
        pass

    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return value


def normalize_number(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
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
                value = normalize_sales_date(value)
            elif canonical_key in NUMBER_KEYS:
                value = normalize_number(value)

            sales_fields[canonical_key] = value

        normalized_items.append(
            {
                "id": item.get("id"),
                "sales_fields": sales_fields,
                "raw_fields": raw_fields,
            }
        )

    return normalized_items
