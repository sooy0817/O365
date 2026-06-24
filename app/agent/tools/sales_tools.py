from langchain_core.tools import tool

from app.agent.o365_response import build_tool_response
from app.sales.sales_service import SalesService


def _get_sales_source_config() -> dict[str, str]:
    import os

    return {
        "hostname": os.getenv("SALES_HOSTNAME", "iam1004.sharepoint.com"),
        "site_path": os.getenv("SALES_SITE_PATH", "/sites/AI"),
        "list_name": os.getenv("SALES_LIST_NAME", "MS_Lists_mockdata"),
    }


def _compact_project(project: dict) -> dict:
    return {
        "project_id": project.get("project_id"),
        "project_name": project.get("project_name"),
        "customer_name": project.get("customer_name"),
        "owner_name": project.get("owner_name"),
        "sales_stage": project.get("sales_stage"),
        "contract_status": project.get("contract_status"),
        "expected_amount": project.get("expected_amount"),
        "contract_due_date": project.get("contract_due_date"),
        "delivery_due_date": project.get("delivery_due_date"),
        "payment_due_date": project.get("payment_due_date"),
        "bid_due_date": project.get("bid_due_date"),
        "proposal_due_date": project.get("proposal_due_date"),
        "project_end_date": project.get("project_end_date"),
        "payment_status": project.get("payment_status"),
        "unpaid_amount": project.get("unpaid_amount"),
        "next_action": project.get("next_action"),
    }


_FIELD_LABELS = {
    "sales_stage": "사업 단계",
    "contract_status": "계약 상태",
    "payment_status": "수금 상태",
    "owner_name": "담당자",
    "contract_due_date": "계약 예정",
    "delivery_due_date": "납품 예정",
    "payment_due_date": "수금 예정",
    "bid_due_date": "입찰 마감",
    "proposal_due_date": "제안서 제출",
    "project_end_date": "프로젝트 종료",
    "expected_amount": "예상 매출",
    "unpaid_amount": "미수금",
}

_FILTER_LABELS = {
    "sales_stage": "사업 단계",
    "contract_status": "계약 상태",
    "payment_status": "수금 상태",
    "owner_name": "담당자",
    "contract_due_date": "계약 예정",
    "delivery_due_date": "납품 예정",
    "payment_due_date": "수금 예정",
    "bid_due_date": "입찰 마감",
    "proposal_due_date": "제안서 제출",
    "project_end_date": "프로젝트 종료",
    "expected_amount": "예상 매출",
    "unpaid_amount": "미수금",
}


def _describe_filters(filters: dict) -> tuple[str, str, list[str]]:
    active = []
    highlights: list[str] = []

    date_label_map = {
        "contract_due_date": "계약 예정",
        "delivery_due_date": "납품 예정",
        "payment_due_date": "수금 예정",
        "bid_due_date": "입찰 마감",
        "proposal_due_date": "제안서 제출",
        "project_end_date": "프로젝트 종료",
    }
    filter_to_field = {
        "contract_due": "contract_due_date",
        "delivery_due": "delivery_due_date",
        "payment_due": "payment_due_date",
        "bid_due": "bid_due_date",
        "proposal_due": "proposal_due_date",
        "project_end": "project_end_date",
        "expected_amount": "expected_amount",
        "unpaid_amount": "unpaid_amount",
    }
    date_order = [
        "contract_due_date",
        "delivery_due_date",
        "payment_due_date",
        "bid_due_date",
        "proposal_due_date",
        "project_end_date",
    ]
    seen_dates = set()

    for key, value in filters.items():
        if value in (None, "", False):
            continue

        if key == "payment_overdue" and value:
            active.append("수금 연체")
            highlights.append("payment_due_date")
            continue

        if key.endswith("_within_days"):
            field = filter_to_field.get(key[: -len("_within_days")], key[: -len("_within_days")])
            label = date_label_map.get(field, field)
            highlights.append(field)
            active.append(f"{label} {value}일 이내")
            seen_dates.add(field)
            continue

        if key.endswith("_period"):
            field = filter_to_field.get(key[: -len("_period")], key[: -len("_period")])
            label = date_label_map.get(field, field)
            period_text = {
                "today": "오늘",
                "tomorrow": "내일",
                "this_week": "이번 주",
                "next_week": "다음 주",
                "this_month": "이번 달",
                "next_month": "다음 달",
            }.get(str(value), str(value))
            highlights.append(field)
            active.append(f"{label} {period_text}")
            seen_dates.add(field)
            continue

        if key.endswith("_from") or key.endswith("_to"):
            field = filter_to_field.get(key.rsplit("_", 1)[0], key.rsplit("_", 1)[0])
            if field in seen_dates:
                continue
            label = date_label_map.get(field, field)
            start = filters.get(f"{field}_from")
            end = filters.get(f"{field}_to")
            if start and end:
                active.append(f"{label} {start} ~ {end}")
            elif start:
                active.append(f"{label} 시작 {start}")
            elif end:
                active.append(f"{label} 종료 {end}")
            else:
                active.append(label)
            highlights.append(field)
            continue

        if key.endswith("_min") or key.endswith("_max"):
            field = filter_to_field.get(key.rsplit("_", 1)[0], key.rsplit("_", 1)[0])
            label = _FILTER_LABELS.get(field, field)
            highlights.append(field)
            if key.endswith("_min") and filters.get(f"{field}_max") is not None:
                active.append(f"{label} 범위")
            elif key.endswith("_min"):
                active.append(f"{label} 이상")
            else:
                active.append(f"{label} 이하")
            continue

        label = _FILTER_LABELS.get(key, key)
        active.append(f"{label} {value}")
        highlights.append(key)

    if not active:
        return "전체 사업", "전체 사업을 보여드립니다.", []

    unique_active = []
    for field in date_order:
        for item in active:
            if item.startswith(date_label_map.get(field, field)) and item not in unique_active:
                unique_active.append(item)
    for item in active:
        if item not in unique_active:
            unique_active.append(item)

    unique_highlights = []
    for item in highlights:
        if item not in unique_highlights:
            unique_highlights.append(item)

    title = " · ".join(unique_active)
    message = f"{title} 조건에 해당하는 사업은 다음과 같습니다."
    return title, message, unique_highlights


def _describe_requested_filter(
    *,
    sales_stage: str | None,
    contract_status: str | None,
    payment_status: str | None,
    owner_name: str | None,
    contract_due_from: str | None,
    contract_due_to: str | None,
    contract_due_period: str | None,
    contract_due_within_days: int | None,
    delivery_due_from: str | None,
    delivery_due_to: str | None,
    delivery_due_period: str | None,
    delivery_due_within_days: int | None,
    payment_due_from: str | None,
    payment_due_to: str | None,
    payment_due_period: str | None,
    payment_due_within_days: int | None,
    payment_overdue: bool,
    bid_due_from: str | None,
    bid_due_to: str | None,
    bid_due_period: str | None,
    bid_due_within_days: int | None,
    proposal_due_from: str | None,
    proposal_due_to: str | None,
    proposal_due_period: str | None,
    proposal_due_within_days: int | None,
    project_end_from: str | None,
    project_end_to: str | None,
    project_end_period: str | None,
    project_end_within_days: int | None,
    expected_amount_min: float | None,
    expected_amount_max: float | None,
    unpaid_amount_min: float | None,
    unpaid_amount_max: float | None,
) -> tuple[str, str, list[str]]:
    filters = {
        "sales_stage": sales_stage,
        "contract_status": contract_status,
        "payment_status": payment_status,
        "owner_name": owner_name,
        "contract_due_from": contract_due_from,
        "contract_due_to": contract_due_to,
        "contract_due_period": contract_due_period,
        "contract_due_within_days": contract_due_within_days,
        "delivery_due_from": delivery_due_from,
        "delivery_due_to": delivery_due_to,
        "delivery_due_period": delivery_due_period,
        "delivery_due_within_days": delivery_due_within_days,
        "payment_due_from": payment_due_from,
        "payment_due_to": payment_due_to,
        "payment_due_period": payment_due_period,
        "payment_due_within_days": payment_due_within_days,
        "payment_overdue": payment_overdue,
        "bid_due_from": bid_due_from,
        "bid_due_to": bid_due_to,
        "bid_due_period": bid_due_period,
        "bid_due_within_days": bid_due_within_days,
        "proposal_due_from": proposal_due_from,
        "proposal_due_to": proposal_due_to,
        "proposal_due_period": proposal_due_period,
        "proposal_due_within_days": proposal_due_within_days,
        "project_end_from": project_end_from,
        "project_end_to": project_end_to,
        "project_end_period": project_end_period,
        "project_end_within_days": project_end_within_days,
        "expected_amount_min": expected_amount_min,
        "expected_amount_max": expected_amount_max,
        "unpaid_amount_min": unpaid_amount_min,
        "unpaid_amount_max": unpaid_amount_max,
    }
    return _describe_filters(filters)


def create_sales_tools(access_token: str):
    service = SalesService(access_token)
    source_config = _get_sales_source_config()

    @tool
    def get_sales_summary() -> dict:
        """전체 영업 현황과 계약·납품·수금 일정 건수, 주요 금액, 상태별 건수를 요약한다."""
        result = service.get_sales_summary(
            hostname=source_config["hostname"],
            site_path=source_config["site_path"],
            list_name=source_config["list_name"],
            top=500,
        )
        return build_tool_response(
            type_="sales_summary",
            title="영업 현황 요약",
            data=result,
        )

    @tool
    def get_sales_pipeline_by_stage() -> dict:
        """영업단계별 사업 건수와 예상매출을 집계한다."""
        result = service.get_sales_pipeline_by_stage(
            hostname=source_config["hostname"],
            site_path=source_config["site_path"],
            list_name=source_config["list_name"],
            top=500,
        )
        return build_tool_response(
            type_="sales_pipeline",
            title="사업 단계 현황",
            data=result,
        )

    @tool
    def get_owner_dashboard() -> dict:
        """담당자별 사업 건수, 예상매출, 예상이익, 미수금을 집계한다."""
        result = service.get_owner_dashboard(
            hostname=source_config["hostname"],
            site_path=source_config["site_path"],
            list_name=source_config["list_name"],
            top=500,
        )
        return build_tool_response(
            type_="sales_summary",
            title="담당자별 실적",
            data=result,
        )

    @tool
    def get_sales_project_detail(project_id: str) -> dict:
        """project_id로 특정 영업 사업의 상세 정보를 조회한다."""
        result = service.get_sales_project_detail(
            hostname=source_config["hostname"],
            site_path=source_config["site_path"],
            list_name=source_config["list_name"],
            project_id=project_id,
            top=500,
        )
        if result.get("found") and isinstance(result.get("project"), dict):
            result["project"] = _compact_project(result["project"])
        return build_tool_response(
            type_="sales_project_detail",
            title="사업 상세 정보",
            data=result,
        )

    @tool
    def search_sales_projects(keyword: str, top: int = 20) -> dict:
        """고객명, 사업명, 담당자, 상태, 메모 등의 키워드로 사업을 검색한다."""
        result = service.search_sales_projects(
            hostname=source_config["hostname"],
            site_path=source_config["site_path"],
            list_name=source_config["list_name"],
            keyword=keyword,
            top=top,
        )
        result["projects"] = [_compact_project(project) for project in result["projects"]]
        return build_tool_response(
            type_="sales_project_list",
            title=f"영업 검색 결과: {keyword}",
            data=result,
        )

    @tool
    def filter_sales_projects(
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
    ) -> dict:
        """상태, 담당자, 주요 마감·예정일 scope, 금액 범위를 AND로 조합해 사업을 조회한다.

        날짜 scope는 from/to, period, within_days 중 하나를 사용한다.
        period 값은 today, tomorrow, this_week, next_week, this_month, next_month다.
        payment_overdue=True이면 오늘 이전 수금예정일을 조회한다.
        날짜와 금액 범위의 양 끝 경계값은 결과에 포함된다.
        """
        result = service.filter_sales_projects(
            hostname=source_config["hostname"],
            site_path=source_config["site_path"],
            list_name=source_config["list_name"],
            sales_stage=sales_stage,
            contract_status=contract_status,
            payment_status=payment_status,
            owner_name=owner_name,
            contract_due_from=contract_due_from,
            contract_due_to=contract_due_to,
            contract_due_period=contract_due_period,
            contract_due_within_days=contract_due_within_days,
            delivery_due_from=delivery_due_from,
            delivery_due_to=delivery_due_to,
            delivery_due_period=delivery_due_period,
            delivery_due_within_days=delivery_due_within_days,
            payment_due_from=payment_due_from,
            payment_due_to=payment_due_to,
            payment_due_period=payment_due_period,
            payment_due_within_days=payment_due_within_days,
            payment_overdue=payment_overdue,
            bid_due_from=bid_due_from,
            bid_due_to=bid_due_to,
            bid_due_period=bid_due_period,
            bid_due_within_days=bid_due_within_days,
            proposal_due_from=proposal_due_from,
            proposal_due_to=proposal_due_to,
            proposal_due_period=proposal_due_period,
            proposal_due_within_days=proposal_due_within_days,
            project_end_from=project_end_from,
            project_end_to=project_end_to,
            project_end_period=project_end_period,
            project_end_within_days=project_end_within_days,
            expected_amount_min=expected_amount_min,
            expected_amount_max=expected_amount_max,
            unpaid_amount_min=unpaid_amount_min,
            unpaid_amount_max=unpaid_amount_max,
            top=500,
        )
        result["projects"] = [_compact_project(project) for project in result["projects"]]
        title_text, message_text, highlight_fields = _describe_requested_filter(
            sales_stage=sales_stage,
            contract_status=contract_status,
            payment_status=payment_status,
            owner_name=owner_name,
            contract_due_from=contract_due_from,
            contract_due_to=contract_due_to,
            contract_due_period=contract_due_period,
            contract_due_within_days=contract_due_within_days,
            delivery_due_from=delivery_due_from,
            delivery_due_to=delivery_due_to,
            delivery_due_period=delivery_due_period,
            delivery_due_within_days=delivery_due_within_days,
            payment_due_from=payment_due_from,
            payment_due_to=payment_due_to,
            payment_due_period=payment_due_period,
            payment_due_within_days=payment_due_within_days,
            payment_overdue=payment_overdue,
            bid_due_from=bid_due_from,
            bid_due_to=bid_due_to,
            bid_due_period=bid_due_period,
            bid_due_within_days=bid_due_within_days,
            proposal_due_from=proposal_due_from,
            proposal_due_to=proposal_due_to,
            proposal_due_period=proposal_due_period,
            proposal_due_within_days=proposal_due_within_days,
            project_end_from=project_end_from,
            project_end_to=project_end_to,
            project_end_period=project_end_period,
            project_end_within_days=project_end_within_days,
            expected_amount_min=expected_amount_min,
            expected_amount_max=expected_amount_max,
            unpaid_amount_min=unpaid_amount_min,
            unpaid_amount_max=unpaid_amount_max,
        )
        for project in result["projects"]:
            project["highlight_fields"] = highlight_fields
        return build_tool_response(
            type_="sales_project_list",
            title=title_text,
            message=message_text,
            data=result,
        )

    @tool
    def get_sales_recommendations(period: str = "this_month") -> dict:
        """계약, 납품, 수금 위험을 분석해 사용자가 검토할 추천 업무를 반환한다."""
        result = service.get_sales_recommendations(
            hostname=source_config["hostname"],
            site_path=source_config["site_path"],
            list_name=source_config["list_name"],
            period=period,
            top=500,
        )
        return build_tool_response(
            type_="sales_recommendations",
            title=f"영업 추천 ({period})",
            data=result,
        )

    return [
        get_sales_summary,
        get_sales_pipeline_by_stage,
        get_owner_dashboard,
        get_sales_project_detail,
        search_sales_projects,
        filter_sales_projects,
        get_sales_recommendations,
    ]


def get_sales_tools(access_token: str):
    return create_sales_tools(access_token)
