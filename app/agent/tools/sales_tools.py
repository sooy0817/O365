from langchain_core.tools import tool

from app.agent.o365_response import build_tool_response
from app.sales.sales_service import SalesService


DEFAULT_HOSTNAME = "iam1004.sharepoint.com"
DEFAULT_SITE_PATH = "/sites/AI"
DEFAULT_LIST_NAME = "MS_Lists_mockdata"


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
        "payment_status": project.get("payment_status"),
        "unpaid_amount": project.get("unpaid_amount"),
        "next_action": project.get("next_action"),
    }


def create_sales_tools(access_token: str):
    service = SalesService(access_token)

    @tool
    def get_sales_summary() -> dict:
        """전체 영업 현황과 계약·납품·수금 일정 건수, 주요 금액, 상태별 건수를 요약한다."""
        result = service.get_sales_summary(
            hostname=DEFAULT_HOSTNAME,
            site_path=DEFAULT_SITE_PATH,
            list_name=DEFAULT_LIST_NAME,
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
            hostname=DEFAULT_HOSTNAME,
            site_path=DEFAULT_SITE_PATH,
            list_name=DEFAULT_LIST_NAME,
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
            hostname=DEFAULT_HOSTNAME,
            site_path=DEFAULT_SITE_PATH,
            list_name=DEFAULT_LIST_NAME,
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
            hostname=DEFAULT_HOSTNAME,
            site_path=DEFAULT_SITE_PATH,
            list_name=DEFAULT_LIST_NAME,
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
            hostname=DEFAULT_HOSTNAME,
            site_path=DEFAULT_SITE_PATH,
            list_name=DEFAULT_LIST_NAME,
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
        expected_amount_min: float | None = None,
        expected_amount_max: float | None = None,
        unpaid_amount_min: float | None = None,
        unpaid_amount_max: float | None = None,
    ) -> dict:
        """상태, 담당자, 예정일 scope, 금액 범위를 AND로 조합해 사업을 조회한다.

        날짜 scope는 from/to, period, within_days 중 하나를 사용한다.
        period 값은 today, tomorrow, this_week, next_week, this_month, next_month다.
        payment_overdue=True이면 오늘 이전 수금예정일을 조회한다.
        날짜와 금액 범위의 양 끝 경계값은 결과에 포함된다.
        """
        result = service.filter_sales_projects(
            hostname=DEFAULT_HOSTNAME,
            site_path=DEFAULT_SITE_PATH,
            list_name=DEFAULT_LIST_NAME,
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
            expected_amount_min=expected_amount_min,
            expected_amount_max=expected_amount_max,
            unpaid_amount_min=unpaid_amount_min,
            unpaid_amount_max=unpaid_amount_max,
            top=500,
        )
        result["projects"] = [_compact_project(project) for project in result["projects"]]
        filter_text = ", ".join(
            f"{key}={value}" for key, value in result["filters"].items()
        ) or "전체"
        return build_tool_response(
            type_="sales_project_list",
            title=f"영업 조건별 사업 ({filter_text})",
            data=result,
        )

    @tool
    def get_sales_recommendations(period: str = "this_month") -> dict:
        """계약, 납품, 수금 위험을 분석해 사용자가 검토할 추천 업무를 반환한다."""
        result = service.get_sales_recommendations(
            hostname=DEFAULT_HOSTNAME,
            site_path=DEFAULT_SITE_PATH,
            list_name=DEFAULT_LIST_NAME,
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
