import calendar
import re
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo


PERIOD_LABELS = {
    "today": "오늘",
    "tomorrow": "내일",
    "this_week": "이번 주",
    "next_week": "다음 주",
    "this_month": "이번 달",
    "next_month": "다음 달",
    "last_month": "지난 달",
    "this_quarter": "이번 분기",
    "next_quarter": "다음 분기",
    "last_quarter": "지난 분기",
    "this_year": "올해",
    "last_year": "작년",
    "next_year": "내년",
}


class SalesTemporalResolver:
    """Normalize sales temporal slots into executable date ranges."""

    def __init__(self, *, timezone: str = "Asia/Seoul"):
        self.timezone = timezone

    def resolve(self, temporal_scope: dict[str, Any] | None) -> dict[str, Any]:
        scope = {
            key: value
            for key, value in dict(temporal_scope or {}).items()
            if value not in (None, "", [])
        }
        if not scope:
            return {}

        date_from = scope.get("date_from")
        date_to = scope.get("date_to")
        if date_from or date_to:
            if date_from:
                scope["date_from"] = str(date_from)[:10]
            if date_to:
                scope["date_to"] = str(date_to)[:10]
            if not scope.get("period_label"):
                scope["period_label"] = self._range_label(
                    scope.get("date_from"),
                    scope.get("date_to"),
                )
            return scope

        today = self._today()
        period = scope.get("period")
        start: date | None = None
        end: date | None = None
        label: str | None = None

        year_quarter = self._extract_year_quarter(scope)
        year_month = self._extract_year_month(scope)
        if year_quarter:
            year, quarter, explicit_year = year_quarter
            start, end = self._fixed_quarter_range(year, quarter)
            label = f"{year}년 {quarter}분기" if explicit_year else f"{quarter}분기"
            scope.pop("period", None)
        elif year_month:
            year, month, explicit_year = year_month
            start, end = self._month_range(date(year, month, 1))
            label = f"{year}년 {month}월" if explicit_year else f"{month}월"
            scope.pop("period", None)
        elif period:
            start, end = self._period_range(str(period), today)
            label = PERIOD_LABELS.get(str(period))

        if start and end:
            scope["date_from"] = start.isoformat()
            scope["date_to"] = end.isoformat()
            if period:
                scope["period"] = period
            if label:
                scope["period_label"] = label

        return scope

    def _today(self) -> date:
        return datetime.now(ZoneInfo(self.timezone)).date()

    @staticmethod
    def _range_label(date_from: str | None, date_to: str | None) -> str:
        if date_from and date_to:
            return f"{date_from}~{date_to}"
        if date_from:
            return f"{date_from}~"
        return f"~{date_to}"

    def _extract_year_month(self, scope: dict[str, Any]) -> tuple[int, int, bool] | None:
        today = self._today()
        raw_values = [
            scope.get("period"),
            scope.get("period_label"),
            scope.get("month"),
            scope.get("year_month"),
        ]
        for value in raw_values:
            if value in (None, ""):
                continue
            text = str(value).strip()

            iso_match = re.fullmatch(r"(\d{4})-(\d{1,2})", text)
            if iso_match:
                year = int(iso_match.group(1))
                month = int(iso_match.group(2))
                if 1 <= month <= 12:
                    return year, month, True

            korean_match = re.fullmatch(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월", text)
            if korean_match:
                explicit_year = korean_match.group(1) is not None
                year = int(korean_match.group(1) or today.year)
                month = int(korean_match.group(2))
                if 1 <= month <= 12:
                    return year, month, explicit_year

        return None

    def _extract_year_quarter(self, scope: dict[str, Any]) -> tuple[int, int, bool] | None:
        today = self._today()
        raw_values = [
            scope.get("period"),
            scope.get("period_label"),
            scope.get("quarter"),
            scope.get("year_quarter"),
        ]
        for value in raw_values:
            if value in (None, ""):
                continue
            text = str(value).strip()
            match = re.fullmatch(r"(?:(\d{4})\s*년\s*)?([1-4])\s*분기", text)
            if match:
                explicit_year = match.group(1) is not None
                return int(match.group(1) or today.year), int(match.group(2)), explicit_year
        return None

    def _period_range(self, period: str, today: date) -> tuple[date | None, date | None]:
        if period == "today":
            return today, today
        if period == "tomorrow":
            tomorrow = today + timedelta(days=1)
            return tomorrow, tomorrow
        if period == "this_week":
            start = today - timedelta(days=today.weekday())
            return start, start + timedelta(days=6)
        if period == "next_week":
            start = today - timedelta(days=today.weekday()) + timedelta(days=7)
            return start, start + timedelta(days=6)
        if period == "this_month":
            return self._month_range(today)
        if period == "next_month":
            return self._month_range(today, 1)
        if period == "last_month":
            return self._month_range(today, -1)
        if period == "this_quarter":
            return self._quarter_range(today)
        if period == "next_quarter":
            return self._quarter_range(today, 1)
        if period == "last_quarter":
            return self._quarter_range(today, -1)
        if period == "this_year":
            return date(today.year, 1, 1), date(today.year, 12, 31)
        if period == "last_year":
            return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
        if period == "next_year":
            return date(today.year + 1, 1, 1), date(today.year + 1, 12, 31)
        return None, None

    @staticmethod
    def _month_range(base: date, offset: int = 0) -> tuple[date, date]:
        month_index = base.year * 12 + base.month - 1 + offset
        year, month_zero = divmod(month_index, 12)
        month = month_zero + 1
        return (
            date(year, month, 1),
            date(year, month, calendar.monthrange(year, month)[1]),
        )

    @staticmethod
    def _quarter_range(base: date, offset: int = 0) -> tuple[date, date]:
        quarter_index = base.year * 4 + (base.month - 1) // 3 + offset
        year, quarter_zero = divmod(quarter_index, 4)
        start_month = quarter_zero * 3 + 1
        start = date(year, start_month, 1)
        end_month = start_month + 2
        end = date(year, end_month, calendar.monthrange(year, end_month)[1])
        return start, end

    @staticmethod
    def _fixed_quarter_range(year: int, quarter: int) -> tuple[date, date]:
        start_month = (quarter - 1) * 3 + 1
        end_month = start_month + 2
        return (
            date(year, start_month, 1),
            date(year, end_month, calendar.monthrange(year, end_month)[1]),
        )
