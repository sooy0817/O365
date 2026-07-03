from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
import re
from zoneinfo import ZoneInfo

from app.lists.lists_service import ListsService
from app.sales.sales_normalizer import normalize_sales_items
from app.sales.sales_schema import SALES_REQUIRED_COLUMNS


INSTALLMENTS = (
    ("advance", "선금"),
    ("interim", "중도금"),
    ("balance", "잔금"),
)


SALES_DATE_FIELDS = {
    "bid_due_date",
    "proposal_due_date",
    "contract_due_date",
    "contract_date",
    "start_due_date",
    "project_end_date",
    "advance_due_date",
    "interim_due_date",
    "balance_due_date",
}


SUMMARY_METRIC_DEFINITIONS = {
    "total_business_amount": "Sum of business_amount across filtered projects.",
    "total_advance_amount": "Sum of advance_amount across filtered projects.",
    "total_interim_amount": "Sum of interim_amount across filtered projects.",
    "total_balance_amount": "Sum of balance_amount across filtered projects.",
    "total_uncollected_amount": (
        "Sum of all unpaid installment amounts across filtered projects, "
        "regardless of due date."
    ),
    "total_expected_collection_amount": (
        "Sum of unpaid installment amounts whose due_date falls within the "
        "requested temporal scope. If no temporal scope is provided, includes "
        "all unpaid scheduled installments with a due date."
    ),
    "total_overdue_amount": "Sum of unpaid installment amounts whose due_date is before today.",
}

SUMMARY_DIRECT_METRIC_PAYLOAD_KEYS = {
    "business_amount": "total_business_amount",
    "advance_amount": "total_advance_amount",
    "interim_amount": "total_interim_amount",
    "balance_amount": "total_balance_amount",
}


class SalesService:
    def __init__(self, access_token: str):
        self.lists_service = ListsService(access_token)

    @staticmethod
    def _today() -> date:
        return datetime.now(ZoneInfo("Asia/Seoul")).date()

    @staticmethod
    def _to_number(value) -> float:
        if value in (None, ""):
            return 0.0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _parse_date(value) -> date | None:
        if not value:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None

    @staticmethod
    def _text(value) -> str:
        return str(value).strip().casefold() if value is not None else ""

    @staticmethod
    def _month_range(base: date, offset: int = 0) -> tuple[date, date]:
        month_index = base.year * 12 + base.month - 1 + offset
        year, month_zero = divmod(month_index, 12)
        start = date(year, month_zero + 1, 1)
        if start.month == 12:
            next_month = date(start.year + 1, 1, 1)
        else:
            next_month = date(start.year, start.month + 1, 1)
        return start, next_month - timedelta(days=1)

    @staticmethod
    def _quarter_range(base: date, offset: int = 0) -> tuple[date, date]:
        quarter_index = base.year * 4 + (base.month - 1) // 3 + offset
        year, quarter_zero = divmod(quarter_index, 4)
        start_month = quarter_zero * 3 + 1
        start = date(year, start_month, 1)
        if start_month == 10:
            next_quarter = date(year + 1, 1, 1)
        else:
            next_quarter = date(year, start_month + 3, 1)
        return start, next_quarter - timedelta(days=1)

    def _resolve_range(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = None,
        within_days: int | None = None,
    ) -> tuple[date | None, date | None]:
        today = self._today()
        if date_from or date_to:
            start = self._parse_date(date_from)
            end = self._parse_date(date_to)
        elif within_days is not None:
            if within_days < 0:
                raise ValueError("within_days must be 0 or greater.")
            start, end = today, today + timedelta(days=within_days)
        elif period == "today":
            start = end = today
        elif period == "tomorrow":
            start = end = today + timedelta(days=1)
        elif period == "this_week":
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=6)
        elif period == "next_week":
            start = today - timedelta(days=today.weekday()) + timedelta(days=7)
            end = start + timedelta(days=6)
        elif period == "this_month":
            start, end = self._month_range(today)
        elif period == "next_month":
            start, end = self._month_range(today, 1)
        elif period == "last_month":
            start, end = self._month_range(today, -1)
        elif period == "this_quarter":
            start, end = self._quarter_range(today)
        elif period == "last_quarter":
            start, end = self._quarter_range(today, -1)
        elif period == "next_quarter":
            start, end = self._quarter_range(today, 1)
        elif period == "this_year":
            start, end = date(today.year, 1, 1), date(today.year, 12, 31)
        elif period == "last_year":
            start, end = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
        elif period == "next_year":
            start, end = date(today.year + 1, 1, 1), date(today.year + 1, 12, 31)
        else:
            start, end = None, None
        if start and end and start > end:
            raise ValueError("date_from cannot be later than date_to.")
        return start, end

    @classmethod
    def _in_range(cls, value, start: date | None, end: date | None) -> bool:
        parsed = cls._parse_date(value)
        if parsed is None:
            return False
        return (start is None or parsed >= start) and (end is None or parsed <= end)


    def get_sales_items(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        raw_result = self.lists_service.get_list_items_by_site_path(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            top=top,
        )
        columns_result = self.lists_service.get_list_columns_by_site_path(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
        )
        display_names = {
            column.get("display_name") for column in columns_result["columns"]
        }
        missing_columns = sorted(SALES_REQUIRED_COLUMNS - display_names)
        if missing_columns:
            raise ValueError(
                "Required sales columns are missing: " + ", ".join(missing_columns)
            )
        return normalize_sales_items(raw_result["items"], columns_result["columns"])

    def _projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ) -> list[dict]:
        return [
            self._enrich_project(item["sales_fields"])
            for item in self.get_sales_items(hostname, site_path, list_name, top)
        ]

    def _enrich_project(self, project: dict) -> dict:
        enriched = dict(project)
        business_amount = self._to_number(project.get("business_amount"))
        schedules = []
        today = self._today()
        for key, label in INSTALLMENTS:
            rate = self._to_number(project.get(f"{key}_rate"))
            due_date = project.get(f"{key}_due_date")
            collected_date = project.get(f"{key}_collected_date")
            amount = business_amount * rate / 100
            parsed_due = self._parse_date(due_date)
            if collected_date:
                status = "수금완료"
            elif parsed_due and parsed_due < today:
                status = "연체"
            elif due_date:
                status = "수금예정"
            else:
                status = "미정"
            schedules.append(
                {
                    "type": key,
                    "label": label,
                    "rate": rate,
                    "amount": amount,
                    "due_date": due_date,
                    "collected_date": collected_date,
                    "status": status,
                }
            )
            enriched[f"{key}_amount"] = amount
        enriched["collection_schedules"] = schedules
        enriched["uncollected_amount"] = sum(
            schedule["amount"]
            for schedule in schedules
            if schedule["rate"] > 0 and not schedule["collected_date"]
        )
        return enriched

    def _iter_uncollected_schedules(self, project: dict) -> list[dict]:
        return [
            schedule
            for schedule in project.get("collection_schedules", [])
            if schedule.get("rate", 0) > 0 and not schedule.get("collected_date")
        ]

    def _expected_collection_amount(
        self,
        projects: list[dict],
        *,
        start: date | None,
        end: date | None,
    ) -> float:
        return sum(
            schedule["amount"]
            for project in projects
            for schedule in self._iter_uncollected_schedules(project)
            if (start is None and end is None and self._parse_date(schedule.get("due_date")) is not None)
            or self._in_range(schedule.get("due_date"), start, end)
        )

    def _overdue_collection_amount(self, projects: list[dict]) -> float:
        today = self._today()
        return sum(
            schedule["amount"]
            for project in projects
            for schedule in self._iter_uncollected_schedules(project)
            if (parsed_due := self._parse_date(schedule.get("due_date"))) is not None
            and parsed_due < today
        )

    def _due_projects(
        self,
        projects: list[dict],
        field_name: str,
        date_from: str | None,
        date_to: str | None,
        period: str | None,
        within_days: int | None,
        excluded_values: set[str] | None = None,
        excluded_field: str | None = None,
    ) -> list[dict]:
        start, end = self._resolve_range(date_from, date_to, period, within_days)
        return [
            project
            for project in projects
            if self._in_range(project.get(field_name), start, end)
            and not (
                excluded_field
                and excluded_values
                and project.get(excluded_field) in excluded_values
            )
        ]

    def _filter_projects_list(
        self,
        projects: list[dict],
        sales_stage: str | None = None,
        contract_status: str | None = None,
        collection_status: str | None = None,
        inspection_status: str | None = None,
        owner_name: str | None = None,
        department: str | None = None,
        priority: str | None = None,
        installment_type: str | None = None,
        uncollected_only: bool = False,
        date_field: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = None,
        within_days: int | None = None,
        business_amount_min: float | None = None,
        business_amount_max: float | None = None,
    ) -> tuple[list[dict], dict]:
        if date_field and date_field not in SALES_DATE_FIELDS:
            raise ValueError(f"Unsupported date field: {date_field}")

        start, end = (None, None)
        if date_field:
            start, end = self._resolve_range(date_from, date_to, period, within_days)

        filters = {
            "sales_stage": sales_stage,
            "contract_status": contract_status,
            "collection_status": collection_status,
            "inspection_status": inspection_status,
            "owner_name": owner_name,
            "department": department,
            "priority": priority,
        }
        active_filters = {
            key: value for key, value in filters.items() if value not in (None, "")
        }

        matched = []
        for project in projects:
            if any(
                self._text(project.get(key)) != self._text(value)
                for key, value in active_filters.items()
            ):
                continue
            if date_field and not self._in_range(project.get(date_field), start, end):
                continue
            amount = self._to_number(project.get("business_amount"))
            if business_amount_min is not None and amount < business_amount_min:
                continue
            if business_amount_max is not None and amount > business_amount_max:
                continue
            if installment_type:
                rate = self._to_number(project.get(f"{installment_type}_rate"))
                collected_date = project.get(f"{installment_type}_collected_date")
                if rate <= 0:
                    continue
                if uncollected_only and collected_date:
                    continue
            matched.append(project)

        return matched, {
            **active_filters,
            "installment_type": installment_type,
            "uncollected_only": uncollected_only if installment_type else None,
            "date_field": date_field,
            "date_from": start.isoformat() if start else None,
            "date_to": end.isoformat() if end else None,
            "business_amount_min": business_amount_min,
            "business_amount_max": business_amount_max,
        }

    def _group_projects(
        self,
        projects: list[dict],
        group_by: str,
        group_date_field: str | None = None,
        *,
        collection_start: date | None = None,
        collection_end: date | None = None,
    ) -> list[dict]:
        if group_by == "date":
            if not group_date_field:
                raise ValueError("group_date_field is required when group_by is date.")
            bucket_field = group_date_field
        else:
            bucket_field = group_by

        grouped = defaultdict(
            lambda: {
                "project_count": 0,
                "business_amount": 0.0,
                "uncollected_amount": 0.0,
                "expected_collection_amount": 0.0,
                "collection_status_counts": Counter(),
                "contract_status_counts": Counter(),
                "overdue_count": 0,
            }
        )
        for project in projects:
            if group_by == "date":
                bucket_value = self._parse_date(project.get(bucket_field))
                bucket = bucket_value.isoformat() if bucket_value else "미정"
            else:
                bucket = project.get(bucket_field) or "미정"
            values = grouped[bucket]
            values["project_count"] += 1
            values["business_amount"] += self._to_number(project.get("business_amount"))
            values["uncollected_amount"] += self._to_number(project.get("uncollected_amount"))
            values["expected_collection_amount"] += sum(
                schedule["amount"]
                for schedule in self._iter_uncollected_schedules(project)
                if (
                    collection_start is None
                    and collection_end is None
                    and self._parse_date(schedule.get("due_date")) is not None
                )
                or self._in_range(schedule.get("due_date"), collection_start, collection_end)
            )
            values["collection_status_counts"][
                project.get("collection_status") or "미정"
            ] += 1
            values["contract_status_counts"][
                project.get("contract_status") or "미정"
            ] += 1
            values["overdue_count"] += sum(
                1
                for schedule in self._iter_uncollected_schedules(project)
                if (parsed_due := self._parse_date(schedule.get("due_date"))) is not None
                and parsed_due < self._today()
            )

        if group_by == "date":
            sort_key = lambda item: (item[0] == "미정", item[0])
        else:
            sort_key = lambda item: (item[1]["business_amount"], item[1]["project_count"])

        return [
            {
                "group": bucket,
                **values,
                "collection_status_counts": dict(values["collection_status_counts"]),
                "contract_status_counts": dict(values["contract_status_counts"]),
                "top_collection_status": max(
                    values["collection_status_counts"].items(),
                    key=lambda item: item[1],
                    default=("미정", 0),
                )[0],
                "top_collection_status_count": max(
                    values["collection_status_counts"].items(),
                    key=lambda item: item[1],
                    default=("미정", 0),
                )[1],
            }
            for bucket, values in sorted(grouped.items(), key=sort_key, reverse=group_by != "date")
        ]

    def get_sales_summary(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        sales_stage: str | None = None,
        contract_status: str | None = None,
        collection_status: str | None = None,
        inspection_status: str | None = None,
        owner_name: str | None = None,
        department: str | None = None,
        priority: str | None = None,
        date_field: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = None,
        period_label: str | None = None,
        within_days: int | None = None,
        business_amount_min: float | None = None,
        business_amount_max: float | None = None,
        aggregation: str | None = None,
        metric: str | None = None,
        date_basis: str | None = None,
        top: int = 500,
    ):

        if metric == "expected_collection_amount":
            metric = "collection_amount"

        metric_summary = None
        collection_start, collection_end = self._resolve_range(
            date_from,
            date_to,
            period,
            within_days,
        )


        if metric == "collection_amount":
            aggregation = aggregation or "sum"

            collection_result = self.get_collection_due_projects(
                hostname=hostname,
                site_path=site_path,
                list_name=list_name,
                date_from=date_from,
                date_to=date_to,
                period=period,
                within_days=within_days,
                top=top,
            )

            projects = collection_result["projects"]
            filters = {
                "period": period,
                "period_label": period_label,
                "date_basis": date_basis or "collection_due",
                "metric": metric,
                "aggregation": aggregation,
                "date_from": date_from,
                "date_to": date_to,
                "within_days": within_days,
            }

            metric_summary = {
                "aggregation": aggregation,
                "metric": metric,
                "date_basis": date_basis or "collection_due",
                "period": period,
                "period_label": period_label,
                "date_from": date_from,
                "date_to": date_to,
                "within_days": within_days,
                "value": collection_result["total_expected_collection_amount"],
                "count": collection_result["count"],
                "items": projects[:50],
            }

        else:
            projects, filters = self._filter_projects_list(
                self._projects(hostname, site_path, list_name, top),
                sales_stage=sales_stage,
                contract_status=contract_status,
                collection_status=collection_status,
                inspection_status=inspection_status,
                owner_name=owner_name,
                department=department,
                priority=priority,
                date_field=date_field,
                date_from=date_from,
                date_to=date_to,
                period=period,
                within_days=within_days,
                business_amount_min=business_amount_min,
                business_amount_max=business_amount_max,
            )

        stage_counts = Counter(project.get("sales_stage") or "미정" for project in projects)
        stage_amounts = defaultdict(float)
        contract_status_amounts = defaultdict(float)
        collection_status_amounts = defaultdict(float)
        inspection_status_amounts = defaultdict(float)
        for project in projects:
            business_amount = self._to_number(project.get("business_amount"))
            stage_amounts[project.get("sales_stage") or "미정"] += business_amount
            contract_status_amounts[project.get("contract_status") or "미정"] += business_amount
            collection_status_amounts[project.get("collection_status") or "미정"] += business_amount
            inspection_status_amounts[project.get("inspection_status") or "미정"] += business_amount
        total_advance_amount = sum(self._to_number(p.get("advance_amount")) for p in projects)
        total_interim_amount = sum(self._to_number(p.get("interim_amount")) for p in projects)
        total_balance_amount = sum(self._to_number(p.get("balance_amount")) for p in projects)
        if metric in SUMMARY_DIRECT_METRIC_PAYLOAD_KEYS:
            aggregation = aggregation or "sum"
            metric_summary = {
                "aggregation": aggregation,
                "metric": metric,
                "value": sum(self._to_number(project.get(metric)) for project in projects),
                "count": len(projects),
                "items": projects[:50],
            }
        return {
            "total_projects": len(projects),
            "total_business_amount": sum(
                self._to_number(p.get("business_amount")) for p in projects
            ),
            "total_advance_amount": total_advance_amount,
            "total_interim_amount": total_interim_amount,
            "total_balance_amount": total_balance_amount,
            "total_uncollected_amount": sum(
                p["uncollected_amount"] for p in projects
            ),
            "total_expected_collection_amount": self._expected_collection_amount(
                projects,
                start=collection_start,
                end=collection_end,
            ),
            "total_overdue_amount": self._overdue_collection_amount(projects),
            "stage_counts": dict(stage_counts),
            "stage_amounts": dict(stage_amounts),
            "contract_status_counts": dict(
                Counter(p.get("contract_status") or "미정" for p in projects)
            ),
            "contract_status_amounts": dict(contract_status_amounts),
            "collection_status_counts": dict(
                Counter(p.get("collection_status") or "미정" for p in projects)
            ),
            "collection_status_amounts": dict(collection_status_amounts),
            "inspection_status_counts": dict(
                Counter(p.get("inspection_status") or "미정" for p in projects)
            ),
            "inspection_status_amounts": dict(inspection_status_amounts),
            "filters": filters,
            "metric_summary": metric_summary,
            "metric_definitions": SUMMARY_METRIC_DEFINITIONS,
        }

    def get_projects_by_stage(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        stage: str | None = None,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        matched = projects if not stage else [p for p in projects if p.get("sales_stage") == stage]
        return {"stage": stage, "count": len(matched), "projects": matched}

    def get_sales_pipeline_by_stage(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        grouped = defaultdict(lambda: {"count": 0, "business_amount": 0.0})
        for project in projects:
            stage = project.get("sales_stage") or "미정"
            grouped[stage]["count"] += 1
            grouped[stage]["business_amount"] += self._to_number(
                project.get("business_amount")
            )
        return {
            "total_projects": len(projects),
            "stages": [{"sales_stage": stage, **values} for stage, values in grouped.items()],
        }

    def get_date_due_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        field_name: str,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = "this_month",
        within_days: int | None = None,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        excluded_field = None
        excluded_values = None
        if field_name == "contract_due_date":
            excluded_field, excluded_values = "contract_status", {"완료", "취소"}
        elif field_name == "project_end_date":
            excluded_field, excluded_values = "sales_stage", {"완료", "실패"}
        matched = self._due_projects(
            projects,
            field_name,
            date_from,
            date_to,
            period,
            within_days,
            excluded_values,
            excluded_field,
        )
        return {"count": len(matched), "date_field": field_name, "projects": matched}

    def get_contract_amount_summary(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = "this_month",
        within_days: int | None = None,
        top: int = 500,
    ):
        result = self.get_date_due_projects(
            hostname,
            site_path,
            list_name,
            "contract_due_date",
            date_from,
            date_to,
            period,
            within_days,
            top,
        )
        result["total_business_amount"] = sum(
            self._to_number(project.get("business_amount"))
            for project in result["projects"]
        )
        return result

    def _collection_matches(
        self,
        projects: list[dict],
        start: date | None,
        end: date | None,
        installment_type: str | None = None,
    ) -> list[dict]:
        matched_projects = []
        for project in projects:
            matched = [
                schedule
                for schedule in project["collection_schedules"]
                if (not installment_type or schedule["type"] == installment_type)
                and schedule["rate"] > 0
                and not schedule["collected_date"]
                and self._in_range(schedule["due_date"], start, end)
            ]
            if matched:
                item = dict(project)
                item["matched_installments"] = matched
                matched_projects.append(item)
        return matched_projects

    @staticmethod
    def _matched_amount(projects: list[dict]) -> float:
        return sum(
            schedule["amount"]
            for project in projects
            for schedule in project.get("matched_installments", [])
        )

    def get_collection_due_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = "this_month",
        within_days: int | None = None,
        installment_type: str | None = None,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        start, end = self._resolve_range(date_from, date_to, period, within_days)
        matched = self._collection_matches(projects, start, end, installment_type)
        return {
            "count": len(matched),
            "total_expected_collection_amount": self._matched_amount(matched),
            "projects": matched,
        }

    def get_overdue_collection_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        installment_type: str | None = None,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        matched = self._collection_matches(
            projects,
            None,
            self._today() - timedelta(days=1),
            installment_type,
        )
        return {
            "count": len(matched),
            "total_overdue_amount": self._matched_amount(matched),
            "projects": matched,
        }

    def get_unpaid_installment_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        installment_type: str,
        top: int = 500,
    ):
        return self.get_overdue_collection_projects(
            hostname,
            site_path,
            list_name,
            installment_type,
            top,
        )

    def get_expected_revenue(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = "this_month",
        top: int = 500,
    ):
        result = self.get_collection_due_projects(
            hostname,
            site_path,
            list_name,
            date_from,
            date_to,
            period,
            None,
            None,
            top,
        )
        return {
            "project_count": result["count"],
            "expected_revenue": result["total_expected_collection_amount"],
            "projects": result["projects"],
        }

    def get_revenue_by_manager(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        metric: str = "business_amount",
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = None,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        grouped = defaultdict(lambda: {"project_count": 0, "amount": 0.0})
        if metric == "expected_collection":
            start, end = self._resolve_range(
                date_from,
                date_to,
                period or "this_month",
                None,
            )
            projects = self._collection_matches(projects, start, end)
        for project in projects:
            owner = project.get("owner_name") or "미정"
            grouped[owner]["project_count"] += 1
            grouped[owner]["amount"] += (
                sum(s["amount"] for s in project.get("matched_installments", []))
                if metric == "expected_collection"
                else self._to_number(project.get("business_amount"))
            )
        return {
            "metric": metric,
            "managers": [
                {"owner_name": owner, **values}
                for owner, values in sorted(
                    grouped.items(),
                    key=lambda item: item[1]["amount"],
                    reverse=True,
                )
            ],
        }

    def get_revenue_by_department(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        grouped = defaultdict(lambda: {"project_count": 0, "amount": 0.0})
        for project in projects:
            department = project.get("department") or "미정"
            grouped[department]["project_count"] += 1
            grouped[department]["amount"] += self._to_number(
                project.get("business_amount")
            )
        return {
            "departments": [
                {"department": department, **values}
                for department, values in sorted(
                    grouped.items(),
                    key=lambda item: item[1]["amount"],
                    reverse=True,
                )
            ]
        }

    def get_sales_group_summary(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        group_by: str,
        group_date_field: str | None = None,
        sales_stage: str | None = None,
        contract_status: str | None = None,
        collection_status: str | None = None,
        inspection_status: str | None = None,
        owner_name: str | None = None,
        department: str | None = None,
        priority: str | None = None,
        date_field: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = None,
        within_days: int | None = None,
        business_amount_min: float | None = None,
        business_amount_max: float | None = None,
        top: int = 500,
    ):
        projects, filters = self._filter_projects_list(
            self._projects(hostname, site_path, list_name, top),
            sales_stage=sales_stage,
            contract_status=contract_status,
            collection_status=collection_status,
            inspection_status=inspection_status,
            owner_name=owner_name,
            department=department,
            priority=priority,
            date_field=date_field,
            date_from=date_from,
            date_to=date_to,
            period=period,
            within_days=within_days,
            business_amount_min=business_amount_min,
            business_amount_max=business_amount_max,
        )
        collection_start, collection_end = self._resolve_range(
            date_from,
            date_to,
            period,
            within_days,
        )
        grouped = self._group_projects(
            projects,
            group_by,
            group_date_field,
            collection_start=collection_start,
            collection_end=collection_end,
        )
        return {
            "total_projects": len(projects),
            "group_by": group_by,
            "group_date_field": group_date_field,
            "groups": grouped,
            "filters": filters,
        }

    def get_owner_dashboard(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        result = self.get_revenue_by_manager(
            hostname,
            site_path,
            list_name,
            top=top,
        )
        return {"total_owners": len(result["managers"]), "owners": result["managers"]}

    def get_sales_project_detail(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        project_id: str,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        project = next(
            (
                p
                for p in projects
                if self._text(p.get("project_id")) == self._text(project_id)
            ),
            None,
        )
        return {"found": project is not None, "project": project}

    @staticmethod
    def _normalize_project_name(value) -> str:
        """Normalize a project title for entity resolution without losing Korean text."""
        return re.sub(r"[^0-9a-z가-힣]", "", str(value or "").casefold())

    def resolve_sales_project(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        project_name: str,
        requested_fields: list[str] | None = None,
        project_id: str | None = None,
        candidate_limit: int = 5,
        top: int = 500,
    ):
        """Resolve one project by ID, exact title, unique partial title, or fuzzy candidates."""
        projects = self._projects(hostname, site_path, list_name, top)
        requested_fields = list(dict.fromkeys(requested_fields or []))

        if project_id:
            project = next(
                (
                    item
                    for item in projects
                    if self._text(item.get("project_id")) == self._text(project_id)
                ),
                None,
            )
            return {
                "status": "matched" if project else "not_found",
                "match_type": "project_id",
                "query": project_name,
                "requested_fields": requested_fields,
                "project": project,
                "candidates": [],
            }

        query = self._normalize_project_name(project_name)
        scored: list[tuple[float, dict]] = []
        exact: list[dict] = []
        partial: list[dict] = []
        for project in projects:
            normalized_name = self._normalize_project_name(project.get("project_name"))
            if not normalized_name:
                continue
            if normalized_name == query:
                exact.append(project)
            if query and (query in normalized_name or normalized_name in query):
                partial.append(project)
            score = SequenceMatcher(None, query, normalized_name).ratio() if query else 0.0
            if query and query in normalized_name:
                score = max(score, 0.9 + min(len(query) / max(len(normalized_name), 1), 1) * 0.09)
            scored.append((score, project))

        score_by_id = {
            id(project): round(score, 4)
            for score, project in scored
        }

        if len(exact) == 1:
            return {
                "status": "matched",
                "match_type": "exact",
                "query": project_name,
                "requested_fields": requested_fields,
                "project": exact[0],
                "candidates": [],
            }

        if len(partial) == 1:
            project = partial[0]
            return {
                "status": "ambiguous",
                "match_type": "unique_partial",
                "query": project_name,
                "requested_fields": requested_fields,
                "project": None,
                "candidates": [
                    {
                        "project_id": project.get("project_id"),
                        "project_name": project.get("project_name"),
                        "customer_name": project.get("customer_name"),
                        "owner_name": project.get("owner_name"),
                        "score": score_by_id.get(id(project), 0.0),
                    }
                ],
            }

        pool = exact or partial
        if not pool:
            fuzzy_threshold = 0.45
            pool = [
                project
                for score, project in sorted(scored, key=lambda item: item[0], reverse=True)
                if score >= fuzzy_threshold
            ]
        candidates = [
            {
                "project_id": project.get("project_id"),
                "project_name": project.get("project_name"),
                "customer_name": project.get("customer_name"),
                "owner_name": project.get("owner_name"),
                "score": score_by_id.get(id(project), 1.0 if project in exact else 0.0),
            }
            for project in pool[: max(candidate_limit, 2)]
        ]
        return {
            "status": "ambiguous" if candidates else "not_found",
            "match_type": "multiple_exact" if exact else "multiple_partial" if partial else "fuzzy",
            "query": project_name,
            "requested_fields": requested_fields,
            "project": None,
            "candidates": candidates,
        }

    def search_sales_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        keyword: str,
        top: int = 20,
    ):
        return self.query_sales_projects(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            keyword=keyword,
            top=top,
        )

    def query_sales_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        keyword: str | None = None,
        sales_stage: str | None = None,
        contract_status: str | None = None,
        collection_status: str | None = None,
        inspection_status: str | None = None,
        owner_name: str | None = None,
        department: str | None = None,
        priority: str | None = None,
        installment_type: str | None = None,
        uncollected_only: bool = False,
        date_field: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = None,
        within_days: int | None = None,
        business_amount_min: float | None = None,
        business_amount_max: float | None = None,
        requested_fields: list[str] | None = None,
        display_fields: list[str] | None = None,
        sort_field: str | None = None,
        sort_direction: str | None = None,
        top: int | None = None,
    ):
        projects = self._projects(hostname, site_path, list_name, 500)
        requested_fields = list(dict.fromkeys(requested_fields or []))
        display_fields = list(dict.fromkeys(display_fields or []))
        fields = (
            "project_id",
            "project_name",
            "customer_name",
            "owner_name",
            "department",
            "project_type",
            "memo",
        )

        matched_keyword = projects
        if keyword not in (None, ""):
            needle = self._text(keyword)
            matched_keyword = [
                project
                for project in projects
                if any(needle in self._text(project.get(field)) for field in fields)
            ]

        matched, filters = self._filter_projects_list(
            matched_keyword,
            sales_stage=sales_stage,
            contract_status=contract_status,
            collection_status=collection_status,
            inspection_status=inspection_status,
            owner_name=owner_name,
            department=department,
            priority=priority,
            installment_type=installment_type,
            uncollected_only=uncollected_only,
            date_field=date_field,
            date_from=date_from,
            date_to=date_to,
            period=period,
            within_days=within_days,
            business_amount_min=business_amount_min,
            business_amount_max=business_amount_max,
        )
        reverse = str(sort_direction or "").strip().lower() == "desc"
        if sort_field == "business_amount":
            matched = sorted(
                matched,
                key=lambda project: self._to_number(project.get("business_amount")),
                reverse=reverse,
            )
        elif sort_field in SALES_DATE_FIELDS:
            matched = sorted(
                matched,
                key=lambda project: (
                    self._parse_date(project.get(sort_field)) is None,
                    self._parse_date(project.get(sort_field)) or date.max,
                ),
                reverse=reverse,
            )
        elif date_field:
            matched = sorted(
                matched,
                key=lambda project: (
                    self._parse_date(project.get(date_field)) is None,
                    self._parse_date(project.get(date_field)) or date.max,
                ),
                reverse=reverse,
            )
        else:
            matched = sorted(
                matched,
                key=lambda project: self._to_number(project.get("business_amount")),
                reverse=True,
            )

        total_business_amount = sum(
            self._to_number(project.get("business_amount")) for project in matched
        )
        owner_counts = defaultdict(int)
        owner_amounts = defaultdict(float)
        for project in matched:
            owner = project.get("owner_name") or "미정"
            owner_counts[owner] += 1
            owner_amounts[owner] += self._to_number(project.get("business_amount"))

        returned_projects = matched[:top] if top is not None else matched
        return {
            "keyword": keyword,
            "count": len(matched),
            "returned_count": len(returned_projects),
            "requested_fields": requested_fields,
            "display_fields": display_fields,
            "sort_field": sort_field,
            "sort_direction": sort_direction,
            "total_business_amount": total_business_amount,
            "average_business_amount": (
                total_business_amount / len(matched) if matched else 0.0
            ),
            "max_business_amount": max(
                (self._to_number(project.get("business_amount")) for project in matched),
                default=0.0,
            ),
            "owner_counts": dict(owner_counts),
            "owner_amounts": dict(owner_amounts),
            "match_mode": "all",
            "filters": filters,
            "projects": returned_projects,
        }

    def filter_sales_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        sales_stage: str | None = None,
        contract_status: str | None = None,
        collection_status: str | None = None,
        inspection_status: str | None = None,
        owner_name: str | None = None,
        department: str | None = None,
        priority: str | None = None,
        installment_type: str | None = None,
        uncollected_only: bool = False,
        date_field: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        period: str | None = None,
        within_days: int | None = None,
        business_amount_min: float | None = None,
        business_amount_max: float | None = None,
        top: int = 500,
    ):
        return self.query_sales_projects(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            sales_stage=sales_stage,
            contract_status=contract_status,
            collection_status=collection_status,
            inspection_status=inspection_status,
            owner_name=owner_name,
            department=department,
            priority=priority,
            installment_type=installment_type,
            uncollected_only=uncollected_only,
            date_field=date_field,
            date_from=date_from,
            date_to=date_to,
            period=period,
            within_days=within_days,
            business_amount_min=business_amount_min,
            business_amount_max=business_amount_max,
            top=top,
        )

    def get_sales_recommendations(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        period: str = "this_month",
        top: int = 500,
    ):
        overdue = self.get_overdue_collection_projects(
            hostname,
            site_path,
            list_name,
            top=top,
        )
        contracts = self.get_date_due_projects(
            hostname,
            site_path,
            list_name,
            "contract_due_date",
            period=period,
            top=top,
        )
        recommendations = []
        for project in overdue["projects"]:
            recommendations.append(
                {
                    "type": "overdue_collection",
                    "priority": "high",
                    "project_id": project.get("project_id"),
                    "project_name": project.get("project_name"),
                    "owner_name": project.get("owner_name"),
                    "reason": "예정일이 지났지만 수금일이 등록되지 않았습니다.",
                    "suggested_action": "고객 수금 일정을 확인해 주세요.",
                }
            )
        for project in contracts["projects"]:
            recommendations.append(
                {
                    "type": "contract_due",
                    "priority": "normal",
                    "project_id": project.get("project_id"),
                    "project_name": project.get("project_name"),
                    "owner_name": project.get("owner_name"),
                    "due_date": project.get("contract_due_date"),
                    "reason": "계약 예정일이 조회 기간에 포함됩니다.",
                    "suggested_action": "계약 진행 상황을 확인해 주세요.",
                }
            )
        return {"count": len(recommendations), "recommendations": recommendations}
