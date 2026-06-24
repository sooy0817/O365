from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.lists.lists_service import ListsService
from app.sales.sales_normalizer import normalize_sales_items


class SalesService:
    def __init__(self, access_token: str):
        self.lists_service = ListsService(access_token)

    @staticmethod
    def _today() -> date:
        return datetime.now(ZoneInfo("Asia/Seoul")).date()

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

        return normalize_sales_items(
            raw_items=raw_result["items"],
            columns=columns_result["columns"],
        )

    def _projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ) -> list[dict]:
        return [item["sales_fields"] for item in self.get_sales_items(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            top=top,
        )]

    @staticmethod
    def _to_number(value):
        if value is None or value == "":
            return 0

        try:
            return float(value)
        except Exception:
            return 0

    @staticmethod
    def _parse_date(value):
        if not value:
            return None

        if isinstance(value, date):
            return value

        try:
            return datetime.fromisoformat(str(value)).date()
        except Exception:
            return None

    @classmethod
    def _is_future_or_today(cls, value, today: date):
        parsed = cls._parse_date(value)
        return parsed is not None and parsed >= today

    @classmethod
    def _is_before_today(cls, value, today: date):
        parsed = cls._parse_date(value)
        return parsed is not None and parsed < today

    @classmethod
    def _days_until(cls, value, today: date):
        parsed = cls._parse_date(value)
        if parsed is None:
            return None
        return (parsed - today).days

    @staticmethod
    def _default_text(value: str | None) -> str:
        return value if value else "미정"

    def get_sales_summary(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        today = self._today()

        total_expected_amount = sum(
            self._to_number(p.get("expected_amount")) for p in projects
        )
        total_purchase_amount = sum(
            self._to_number(p.get("purchase_amount")) for p in projects
        )
        total_expected_profit = sum(
            self._to_number(p.get("expected_profit")) for p in projects
        )
        total_unpaid_amount = sum(
            self._to_number(p.get("unpaid_amount")) for p in projects
        )

        stage_counter = Counter(
            self._default_text(p.get("sales_stage")) for p in projects
        )
        contract_status_counter = Counter(
            self._default_text(p.get("contract_status")) for p in projects
        )
        payment_status_counter = Counter(
            self._default_text(p.get("payment_status")) for p in projects
        )

        contract_due = [
            project
            for project in projects
            if self._is_future_or_today(project.get("contract_due_date"), today)
        ]
        delivery_due = [
            project
            for project in projects
            if self._is_future_or_today(project.get("delivery_due_date"), today)
        ]
        payment_due = [
            project
            for project in projects
            if self._is_future_or_today(project.get("payment_due_date"), today)
        ]
        overdue_payment = [
            project
            for project in projects
            if self._is_before_today(project.get("payment_due_date"), today)
            and self._to_number(project.get("unpaid_amount")) > 0
        ]

        owner_amount = defaultdict(float)
        for project in projects:
            owner = self._default_text(project.get("owner_name"))
            owner_amount[owner] += self._to_number(project.get("expected_amount"))

        return {
            "total_projects": len(projects),
            "total_expected_amount": total_expected_amount,
            "total_purchase_amount": total_purchase_amount,
            "total_expected_profit": total_expected_profit,
            "total_unpaid_amount": total_unpaid_amount,
            "stage_counts": dict(stage_counter),
            "contract_status_counts": dict(contract_status_counter),
            "payment_status_counts": dict(payment_status_counter),
            "contract_due_count": len(contract_due),
            "delivery_due_count": len(delivery_due),
            "payment_due_count": len(payment_due),
            "overdue_payment_count": len(overdue_payment),
            "owner_expected_amount": dict(owner_amount),
        }

    def get_sales_pipeline_by_stage(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        stage_counter = Counter(
            self._default_text(project.get("sales_stage")) for project in projects
        )
        stage_amount = defaultdict(float)

        for project in projects:
            stage = self._default_text(project.get("sales_stage"))
            stage_amount[stage] += self._to_number(project.get("expected_amount"))

        return {
            "total_projects": len(projects),
            "stages": [
                {
                    "sales_stage": stage,
                    "count": count,
                    "expected_amount": stage_amount[stage],
                }
                for stage, count in stage_counter.most_common()
            ],
        }

    def _get_period_range(self, period: str, today: date):
        if period == "today":
            return today, today

        if period == "tomorrow":
            tomorrow = today + timedelta(days=1)
            return tomorrow, tomorrow

        if period == "this_week":
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=6)
            return start, end

        if period == "next_week":
            start = today - timedelta(days=today.weekday()) + timedelta(days=7)
            end = start + timedelta(days=6)
            return start, end

        if period == "this_month":
            start = today.replace(day=1)
            if today.month == 12:
                end = today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
            else:
                end = today.replace(month=today.month + 1, day=1) - timedelta(days=1)
            return start, end

        if period == "next_month":
            if today.month == 12:
                start = today.replace(year=today.year + 1, month=1, day=1)
            else:
                start = today.replace(month=today.month + 1, day=1)
            if start.month == 12:
                end = start.replace(year=start.year + 1, month=1, day=1) - timedelta(days=1)
            else:
                end = start.replace(month=start.month + 1, day=1) - timedelta(days=1)
            return start, end

        return None, None

    def _is_in_period(self, value, start_date: date | None, end_date: date | None):
        if not start_date or not end_date:
            return True

        parsed = self._parse_date(value)
        return parsed is not None and start_date <= parsed <= end_date

    def get_projects_due_by_field(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        field_name: str,
        period: str = "this_month",
        top: int = 500,
    ):
        period_parameter = {
            "contract_due_date": "contract_due_period",
            "delivery_due_date": "delivery_due_period",
            "payment_due_date": "payment_due_period",
        }.get(field_name)
        if period_parameter is None:
            raise ValueError(f"지원하지 않는 예정일 필드입니다: {field_name}")
        return self.filter_sales_projects(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            top=top,
            **{period_parameter: period},
        )

    def get_projects_due_within_days(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        field_name: str,
        days: int = 3,
        top: int = 500,
    ):
        within_parameter = {
            "contract_due_date": "contract_due_within_days",
            "delivery_due_date": "delivery_due_within_days",
            "payment_due_date": "payment_due_within_days",
        }.get(field_name)
        if within_parameter is None:
            raise ValueError(f"지원하지 않는 예정일 필드입니다: {field_name}")
        return self.filter_sales_projects(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            top=top,
            **{within_parameter: days},
        )

    def get_contract_due_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        period: str = "this_month",
        top: int = 500,
    ):
        return self.get_projects_due_by_field(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            field_name="contract_due_date",
            period=period,
            top=top,
        )

    def get_contract_due_projects_within(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        days: int = 3,
        top: int = 500,
    ):
        return self.get_projects_due_within_days(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            field_name="contract_due_date",
            days=days,
            top=top,
        )

    def get_delivery_due_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        period: str = "this_month",
        top: int = 500,
    ):
        return self.get_projects_due_by_field(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            field_name="delivery_due_date",
            period=period,
            top=top,
        )

    def get_delivery_due_projects_within(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        days: int = 3,
        top: int = 500,
    ):
        return self.get_projects_due_within_days(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            field_name="delivery_due_date",
            days=days,
            top=top,
        )

    def get_payment_due_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        period: str = "this_month",
        top: int = 500,
    ):
        return self.get_projects_due_by_field(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            field_name="payment_due_date",
            period=period,
            top=top,
        )

    def get_payment_due_projects_within(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        days: int = 3,
        top: int = 500,
    ):
        return self.get_projects_due_within_days(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            field_name="payment_due_date",
            days=days,
            top=top,
        )

    def get_overdue_payment_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        result = self.filter_sales_projects(
            hostname=hostname,
            site_path=site_path,
            list_name=list_name,
            payment_overdue=True,
            unpaid_amount_min=1,
            top=top,
        )
        result["total_unpaid_amount"] = sum(
            self._to_number(project.get("unpaid_amount"))
            for project in result["projects"]
        )
        return result

    def get_owner_dashboard(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        dashboard = {}

        for project in projects:
            owner = self._default_text(project.get("owner_name"))
            if owner not in dashboard:
                dashboard[owner] = {
                    "project_count": 0,
                    "expected_amount": 0,
                    "expected_profit": 0,
                    "unpaid_amount": 0,
                }

            dashboard[owner]["project_count"] += 1
            dashboard[owner]["expected_amount"] += self._to_number(
                project.get("expected_amount")
            )
            dashboard[owner]["expected_profit"] += self._to_number(
                project.get("expected_profit")
            )
            dashboard[owner]["unpaid_amount"] += self._to_number(
                project.get("unpaid_amount")
            )

        return {
            "total_owners": len(dashboard),
            "owners": [
                {"owner_name": owner, **metrics}
                for owner, metrics in sorted(
                    dashboard.items(),
                    key=lambda item: item[1]["expected_amount"],
                    reverse=True,
                )
            ],
        }

    def get_sales_project_detail(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        project_id: str,
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)

        for project in projects:
            if str(project.get("project_id")) == str(project_id):
                return {
                    "found": True,
                    "project": project,
                }

        return {
            "found": False,
            "project_id": project_id,
        }

    @staticmethod
    def _normalize_filter_value(value) -> str:
        if value is None:
            return ""
        return "".join(str(value).split()).casefold()

    def _resolve_date_filter(
        self,
        field_name: str,
        from_value: str | None,
        to_value: str | None,
        period: str | None,
        within_days: int | None,
        overdue: bool,
        today: date,
    ) -> tuple[date | None, date | None]:
        has_explicit_range = bool(from_value or to_value)
        mode_count = sum(
            (
                has_explicit_range,
                bool(period),
                within_days is not None,
                overdue,
            )
        )
        if mode_count > 1:
            raise ValueError(
                f"{field_name}: from/to, period, within_days, overdue 중 하나만 사용할 수 있습니다."
            )

        if has_explicit_range:
            start = self._parse_date(from_value) if from_value else None
            end = self._parse_date(to_value) if to_value else None
            if from_value and start is None:
                raise ValueError(f"{field_name}_from은 YYYY-MM-DD 형식이어야 합니다.")
            if to_value and end is None:
                raise ValueError(f"{field_name}_to는 YYYY-MM-DD 형식이어야 합니다.")
        elif period:
            start, end = self._get_period_range(period, today)
            if start is None or end is None:
                raise ValueError(f"지원하지 않는 기간입니다: {period}")
        elif within_days is not None:
            if within_days < 0:
                raise ValueError("within_days는 0 이상이어야 합니다.")
            start, end = today, today + timedelta(days=within_days)
        elif overdue:
            start, end = None, today - timedelta(days=1)
        else:
            return None, None

        if start is not None and end is not None and start > end:
            raise ValueError(f"{field_name}: 시작일은 종료일보다 늦을 수 없습니다.")
        return start, end

    def filter_sales_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        sales_stage: str | None = None,
        contract_status: str | None = None,
        payment_status: str | None = None,
        owner_name: str | None = None,
        contract_due_from: str | None = None,
        contract_due_to: str | None = None,
        contract_due_period: str | None = None,
        contract_due_within_days: int | None = None,
        delivery_due_from: str | None = None,
        delivery_due_to: str | None = None,
        delivery_due_period: str | None = None,
        delivery_due_within_days: int | None = None,
        payment_due_from: str | None = None,
        payment_due_to: str | None = None,
        payment_due_period: str | None = None,
        payment_due_within_days: int | None = None,
        payment_overdue: bool = False,
        bid_due_from: str | None = None,
        bid_due_to: str | None = None,
        bid_due_period: str | None = None,
        bid_due_within_days: int | None = None,
        proposal_due_from: str | None = None,
        proposal_due_to: str | None = None,
        proposal_due_period: str | None = None,
        proposal_due_within_days: int | None = None,
        project_end_from: str | None = None,
        project_end_to: str | None = None,
        project_end_period: str | None = None,
        project_end_within_days: int | None = None,
        expected_amount_min: float | None = None,
        expected_amount_max: float | None = None,
        unpaid_amount_min: float | None = None,
        unpaid_amount_max: float | None = None,
        top: int = 500,
    ):
        text_filters = {
            "sales_stage": sales_stage,
            "contract_status": contract_status,
            "payment_status": payment_status,
            "owner_name": owner_name,
        }
        active_text_filters = {
            key: value
            for key, value in text_filters.items()
            if value is not None and str(value).strip()
        }
        today = self._today()
        date_filters = {
            "contract_due_date": self._resolve_date_filter(
                "contract_due_date",
                contract_due_from,
                contract_due_to,
                contract_due_period,
                contract_due_within_days,
                False,
                today,
            ),
            "delivery_due_date": self._resolve_date_filter(
                "delivery_due_date",
                delivery_due_from,
                delivery_due_to,
                delivery_due_period,
                delivery_due_within_days,
                False,
                today,
            ),
            "payment_due_date": self._resolve_date_filter(
                "payment_due_date",
                payment_due_from,
                payment_due_to,
                payment_due_period,
                payment_due_within_days,
                payment_overdue,
                today,
            ),
            "bid_due_date": self._resolve_date_filter(
                "bid_due_date",
                bid_due_from,
                bid_due_to,
                bid_due_period,
                bid_due_within_days,
                False,
                today,
            ),
            "proposal_due_date": self._resolve_date_filter(
                "proposal_due_date",
                proposal_due_from,
                proposal_due_to,
                proposal_due_period,
                proposal_due_within_days,
                False,
                today,
            ),
            "project_end_date": self._resolve_date_filter(
                "project_end_date",
                project_end_from,
                project_end_to,
                project_end_period,
                project_end_within_days,
                False,
                today,
            ),
        }
        amount_filters = {
            "expected_amount": (expected_amount_min, expected_amount_max),
            "unpaid_amount": (unpaid_amount_min, unpaid_amount_max),
        }
        projects = self._projects(hostname, site_path, list_name, top)

        def _matches(project: dict) -> bool:
            text_matches = all(
                self._normalize_filter_value(project.get(field_name))
                == self._normalize_filter_value(expected)
                for field_name, expected in active_text_filters.items()
            )
            if not text_matches:
                return False

            for field_name, (from_value, to_value) in date_filters.items():
                if not from_value and not to_value:
                    continue
                project_date = self._parse_date(project.get(field_name))
                from_date = self._parse_date(from_value)
                to_date = self._parse_date(to_value)
                if project_date is None:
                    return False
                if from_date is not None and project_date < from_date:
                    return False
                if to_date is not None and project_date > to_date:
                    return False

            for field_name, (minimum, maximum) in amount_filters.items():
                if minimum is None and maximum is None:
                    continue
                amount = self._to_number(project.get(field_name))
                if minimum is not None and amount < minimum:
                    return False
                if maximum is not None and amount > maximum:
                    return False

            return True

        matched = [project for project in projects if _matches(project)]
        active_filters = dict(active_text_filters)
        for field_name, (from_value, to_value) in date_filters.items():
            if from_value:
                active_filters[f"{field_name}_from"] = from_value
            if to_value:
                active_filters[f"{field_name}_to"] = to_value
        for field_name, (minimum, maximum) in amount_filters.items():
            if minimum is not None:
                active_filters[f"{field_name}_min"] = minimum
            if maximum is not None:
                active_filters[f"{field_name}_max"] = maximum

        return {
            "count": len(matched),
            "filters": active_filters,
            "match_mode": "all",
            "projects": matched,
        }

    def search_sales_projects(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        keyword: str,
        top: int = 500,
    ):
        needle = keyword.strip().lower()
        projects = self._projects(hostname, site_path, list_name, top)

        if not needle:
            return {
                "keyword": keyword,
                "count": 0,
                "projects": [],
            }

        def _matches(project: dict) -> bool:
            haystack = " ".join(
                str(project.get(field, ""))
                for field in (
                    "project_id",
                    "project_name",
                    "customer_name",
                    "owner_name",
                    "sales_stage",
                    "contract_status",
                    "payment_status",
                    "next_action",
                    "memo",
                )
            ).lower()
            return needle in haystack

        matched = [project for project in projects if _matches(project)]

        return {
            "keyword": keyword,
            "count": len(matched),
            "projects": matched,
        }

    def get_sales_recommendations(
        self,
        hostname: str,
        site_path: str,
        list_name: str,
        period: str = "this_month",
        top: int = 500,
    ):
        projects = self._projects(hostname, site_path, list_name, top)
        today = self._today()
        start_date, end_date = self._get_period_range(period, today)
        recommendations = []

        for project in projects:
            project_id = str(project.get("project_id") or project.get("id") or "")
            project_name = self._default_text(project.get("project_name"))
            owner_name = self._default_text(project.get("owner_name"))
            contract_days = self._days_until(project.get("contract_due_date"), today)
            delivery_days = self._days_until(project.get("delivery_due_date"), today)
            payment_days = self._days_until(project.get("payment_due_date"), today)
            unpaid_amount = self._to_number(project.get("unpaid_amount"))

            if contract_days is not None and contract_days <= 7:
                recommendations.append(
                    {
                        "id": f"{project_id}:contract_follow_up",
                        "type": "follow_up",
                        "priority": "high" if contract_days <= 3 else "medium",
                        "project_id": project_id,
                        "project_name": project_name,
                        "owner_name": owner_name,
                        "due_date": project.get("contract_due_date"),
                        "reason": f"계약 예정일이 {contract_days}일 남았습니다.",
                        "suggested_action": "Planner follow-up task",
                    }
                )

            if delivery_days is not None and delivery_days <= 7:
                recommendations.append(
                    {
                        "id": f"{project_id}:delivery_follow_up",
                        "type": "delivery",
                        "priority": "high" if delivery_days <= 3 else "medium",
                        "project_id": project_id,
                        "project_name": project_name,
                        "owner_name": owner_name,
                        "due_date": project.get("delivery_due_date"),
                        "reason": f"납품 예정일이 {delivery_days}일 남았습니다.",
                        "suggested_action": "Calendar reminder or Planner task",
                    }
                )

            if payment_days is not None and payment_days <= 7 and unpaid_amount > 0:
                recommendations.append(
                    {
                        "id": f"{project_id}:payment_follow_up",
                        "type": "payment",
                        "priority": "high" if payment_days <= 0 else "medium",
                        "project_id": project_id,
                        "project_name": project_name,
                        "owner_name": owner_name,
                        "due_date": project.get("payment_due_date"),
                        "reason": "수금 예정일이 임박했거나 지났고 미수금이 남아 있습니다.",
                        "suggested_action": "To Do or follow-up task",
                    }
                )

            if unpaid_amount > 0 and self._is_before_today(
                project.get("payment_due_date"),
                today,
            ):
                recommendations.append(
                    {
                        "id": f"{project_id}:overdue_payment",
                        "type": "overdue_payment",
                        "priority": "high",
                        "project_id": project_id,
                        "project_name": project_name,
                        "owner_name": owner_name,
                        "due_date": project.get("payment_due_date"),
                        "reason": "수금 예정일이 지났고 미수금이 남아 있습니다.",
                        "suggested_action": "Immediate collection follow-up",
                    }
                )

        if start_date and end_date:
            recommendations = [
                recommendation
                for recommendation in recommendations
                if self._is_in_period(
                    recommendation.get("due_date"),
                    start_date,
                    end_date,
                )
                or recommendation["type"] == "overdue_payment"
            ]

        return {
            "period": period,
            "count": len(recommendations),
            "recommendations": recommendations,
        }
