import os

from langchain_core.tools import tool

from app.agent.o365_response import build_tool_response
from app.sales.sales_service import SalesService


DATE_FIELD_LABELS = {
    "bid_due_date": "입찰 마감",
    "proposal_due_date": "제안서 제출",
    "contract_due_date": "계약 예정",
    "contract_date": "계약일",
    "start_due_date": "착수 예정",
    "project_end_date": "프로젝트 종료",
    "advance_due_date": "선금 예정",
    "interim_due_date": "중도금 예정",
    "balance_due_date": "잔금 예정",
}

PERIOD_LABELS = {
    "today": "오늘",
    "tomorrow": "내일",
    "this_week": "이번 주",
    "next_week": "다음 주",
    "this_month": "이번 달",
    "last_month": "지난 달",
    "next_month": "다음 달",
    "this_quarter": "이번 분기",
    "last_quarter": "지난 분기",
    "next_quarter": "다음 분기",
}

SUMMARY_FIELD_LABELS = {
    "sales_stage": "사업 단계",
    "contract_status": "계약 상태",
    "collection_status": "수금 상태",
    "inspection_status": "검수 상태",
    "owner_name": "담당자",
    "department": "부서",
    "priority": "우선순위",
}

GROUP_BY_LABELS = {
    "department": "부서",
    "owner_name": "담당자",
    "sales_stage": "사업 단계",
    "contract_status": "계약 상태",
    "collection_status": "수금 상태",
    "inspection_status": "검수 상태",
    "priority": "우선순위",
}


INSTALLMENT_LABELS = {
    "advance": "선금",
    "interim": "중도금",
    "balance": "잔금",
}


def _get_sales_source_config() -> dict[str, str]:
    return {
        "hostname": os.getenv("SALES_HOSTNAME", "iam1004.sharepoint.com"),
        "site_path": os.getenv("SALES_SITE_PATH", "/sites/AI"),
        "list_name": os.getenv("SALES_LIST_NAME", "MS_Lists_20260624_v6"),
    }


def _compact_project(
    project: dict,
    highlight_fields: list[str] | None = None,
    display_fields: list[str] | None = None,
    recommended_fields: list[str] | None = None,
    baseline_fields: list[str] | None = None,
) -> dict:
    keys = (
        "project_id",
        "project_name",
        "customer_name",
        "owner_name",
        "department",
        "project_type",
        "sales_stage",
        "priority",
        "memo",
        "bid_due_date",
        "proposal_due_date",
        "contract_due_date",
        "contract_date",
        "start_due_date",
        "project_end_date",
        "business_amount",
        "payment_terms",
        "advance_rate",
        "interim_rate",
        "balance_rate",
        "advance_due_date",
        "advance_collected_date",
        "interim_due_date",
        "interim_collected_date",
        "balance_due_date",
        "balance_collected_date",
        "contract_status",
        "collection_status",
        "inspection_status",
        "tax_invoice_date",
        "advance_amount",
        "interim_amount",
        "balance_amount",
        "uncollected_amount",
        "collection_schedules",
        "matched_installments",
    )
    
    # Include requested highlight fields even if their values are None
    result = {key: project.get(key) for key in keys if project.get(key) is not None}
    
    # Ensure highlight fields are included even if None
    if display_fields:
        for field in display_fields:
            if field not in result and field in keys:
                result[field] = project.get(field)
        result["display_fields"] = display_fields

    if recommended_fields:
        result["recommended_fields"] = recommended_fields

    if baseline_fields:
        result["baseline_fields"] = baseline_fields

    if highlight_fields:
        for field in highlight_fields:
            if field not in result and field in keys:
                result[field] = project.get(field)
        result["highlight_fields"] = highlight_fields
        
    return result


def _compact_projects(
    result: dict,
    highlight_fields: list[str] | None = None,
    display_fields: list[str] | None = None,
    recommended_fields: list[str] | None = None,
    baseline_fields: list[str] | None = None,
) -> dict:
    result = dict(result)
    result["projects"] = [
        _compact_project(
            project,
            highlight_fields,
            display_fields,
            recommended_fields,
            baseline_fields,
        )
        for project in result.get("projects", [])
    ]
    return result


def _query_result_copy(
    result: dict,
    highlight_fields: list[str] | None = None,
    display_fields: list[str] | None = None,
    recommended_fields: list[str] | None = None,
    baseline_fields: list[str] | None = None,
    query_context: dict | None = None,
) -> dict:
    payload = _compact_projects(
        result,
        highlight_fields,
        display_fields,
        recommended_fields,
        baseline_fields,
    )
    if display_fields:
        payload["display_fields"] = list(display_fields)
    if highlight_fields:
        payload["highlight_fields"] = list(highlight_fields)
    if recommended_fields:
        payload["recommended_fields"] = list(recommended_fields)
    if baseline_fields:
        payload["baseline_fields"] = list(baseline_fields)
    if query_context:
        payload["query_context"] = query_context
    return payload


def _scope_label(
    period: str | None,
    date_from: str | None,
    date_to: str | None,
    within_days: int | None,
) -> str:
    if within_days is not None:
        return f"{within_days}일 이내"
    if date_from or date_to:
        return f"{date_from or '시작일'}부터 {date_to or '종료일'}까지"
    return PERIOD_LABELS.get(period or "", period or "선택한 기간")


def _summary_scope_text(filters: dict | None) -> str:
    parts = []
    for key, label in SUMMARY_FIELD_LABELS.items():
        value = (filters or {}).get(key)
        if value not in (None, ""):
            parts.append(f"{label}가 '{value}'인 사업")
    date_field = (filters or {}).get("date_field")
    date_from = (filters or {}).get("date_from")
    date_to = (filters or {}).get("date_to")
    amount_min = (filters or {}).get("business_amount_min")
    amount_max = (filters or {}).get("business_amount_max")
    if date_field and (date_from or date_to):
        field_label = DATE_FIELD_LABELS.get(date_field, date_field)
        parts.append(
            f"{field_label}이 {date_from or '시작일 미정'}부터 {date_to or '종료일 미정'}까지인 사업"
        )
    if amount_min is not None or amount_max is not None:
        if amount_min is not None and amount_max is not None:
            parts.append(f"사업금액이 {amount_min} 이상 {amount_max} 이하인 사업")
        elif amount_min is not None:
            parts.append(f"사업금액이 {amount_min} 이상인 사업")
        elif amount_max is not None:
            parts.append(f"사업금액이 {amount_max} 이하인 사업")
    return ", ".join(parts) if parts else "전체 사업"


def _group_scope_text(group_by: str | None, group_date_field: str | None) -> str:
    if group_by == "date":
        field_label = DATE_FIELD_LABELS.get(group_date_field or "", group_date_field or "날짜")
        return f"{field_label}별"
    if group_by in GROUP_BY_LABELS:
        return f"{GROUP_BY_LABELS[group_by]}별"
    return "그룹 요약"


def create_sales_tools(access_token: str):
    service = SalesService(access_token)
    source = _get_sales_source_config()

    def source_args() -> dict:
        return dict(source)

    def due_result(
        field_name: str,
        period: str | None,
        date_from: str | None,
        date_to: str | None,
        within_days: int | None,
    ) -> dict:
        return service.get_date_due_projects(
            **source_args(),
            field_name=field_name,
            period=period,
            date_from=date_from,
            date_to=date_to,
            within_days=within_days,
        )

    @tool
    def get_sales_summary(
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
    ) -> dict:
        """전체 사업 또는 상태/담당자/부서/날짜/금액 조건에 맞는 영업 현황을 요약한다."""
        result = service.get_sales_summary(
            **source_args(),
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
            period_label=period_label,
            within_days=within_days,
            business_amount_min=business_amount_min,
            business_amount_max=business_amount_max,
            aggregation=aggregation,
            metric=metric,
            date_basis=date_basis,
        )

        metric_summary = result.get("metric_summary") or {}

        if metric_summary.get("metric") in {"collection_amount", "expected_collection_amount"}:
            value = metric_summary.get("value") or 0
            count = metric_summary.get("count") or 0
            label = metric_summary.get("period_label") or period_label or "선택한 기간"
            return build_tool_response(
                type_="sales_summary",
                title="예상 수금액 요약",
                message=f"{label} 예상 수금액은 {value:,.0f}원입니다. 수금 예정 대상은 {count}건입니다.",
                data=result,
            )
        scope_text = _summary_scope_text(result.get("filters"))
        is_filtered = any(
            value not in (None, "")
            for value in (result.get("filters") or {}).values()
        )
        return build_tool_response(
            type_="sales_summary",
            title="조건별 영업 현황 요약" if is_filtered else "전체 영업 현황 요약",
            message=(
                f"{scope_text}만 포함해 영업 현황을 요약한 결과입니다. "
                "아래 수치는 선택한 조건으로 집계되었습니다."
            )
            if is_filtered
            else (
                "전체 사업을 기준으로 영업 현황을 요약한 결과입니다. "
                "아래 수치는 전체 사업 기준 집계입니다."
            ),
            data=result,
        )

    @tool
    def get_projects_by_stage(stage: str) -> dict:
        """특정 사업단계에 해당하는 사업을 조회한다."""
        result = service.get_projects_by_stage(**source_args(), stage=stage)
        return build_tool_response(
            type_="sales_project_list",
            title=f"사업단계: {stage}",
            message=f"사업단계가 {stage}인 사업은 다음과 같습니다.",
            data=_compact_projects(result, ["sales_stage"]),
        )

    @tool
    def get_bid_due_projects(
        period: str | None = "this_month",
        date_from: str | None = None,
        date_to: str | None = None,
        within_days: int | None = None,
    ) -> dict:
        """입찰마감일이 지정 기간에 포함되는 사업을 조회한다."""
        result = due_result("bid_due_date", period, date_from, date_to, within_days)
        scope = _scope_label(period, date_from, date_to, within_days)
        return build_tool_response(
            type_="sales_project_list",
            title=f"입찰 마감 · {scope}",
            message=f"{scope} 기준 입찰 마감 사업은 다음과 같습니다.",
            data=_compact_projects(result, ["bid_due_date"]),
        )

    @tool
    def get_proposal_due_projects(
        period: str | None = "this_month",
        date_from: str | None = None,
        date_to: str | None = None,
        within_days: int | None = None,
    ) -> dict:
        """제안서 제출일이 지정 기간에 포함되는 사업을 조회한다."""
        result = due_result(
            "proposal_due_date", period, date_from, date_to, within_days
        )
        scope = _scope_label(period, date_from, date_to, within_days)
        return build_tool_response(
            type_="sales_project_list",
            title=f"제안서 제출 · {scope}",
            message=f"{scope} 기준 제안서 제출 예정 사업은 다음과 같습니다.",
            data=_compact_projects(result, ["proposal_due_date"]),
        )

    @tool
    def get_contract_due_projects(
        period: str | None = "this_month",
        date_from: str | None = None,
        date_to: str | None = None,
        within_days: int | None = None,
    ) -> dict:
        """계약예정일이 기간 내에 있고 계약상태가 완료/취소가 아닌 사업을 조회한다."""
        result = due_result("contract_due_date", period, date_from, date_to, within_days)
        scope = _scope_label(period, date_from, date_to, within_days)
        return build_tool_response(
            type_="sales_project_list",
            title=f"계약 예정 · {scope}",
            message=f"{scope} 기준 계약 예정 사업은 다음과 같습니다.",
            data=_compact_projects(result, ["contract_due_date", "contract_status"]),
        )

    @tool
    def get_contract_amount_summary(
        period: str | None = "this_month",
        date_from: str | None = None,
        date_to: str | None = None,
        within_days: int | None = None,
    ) -> dict:
        """기간 내 계약 예정 사업의 건수와 사업금액 합계를 계산한다."""
        result = service.get_contract_amount_summary(
            **source_args(),
            period=period,
            date_from=date_from,
            date_to=date_to,
            within_days=within_days,
        )
        return build_tool_response(
            type_="sales_amount_summary",
            title="계약 예정 금액",
            message="조회 기간에 포함된 계약 예정 사업의 금액 요약입니다.",
            data=_compact_projects(result, ["contract_due_date", "business_amount"]),
        )

    @tool
    def get_collection_due_projects(
        period: str | None = "this_month",
        date_from: str | None = None,
        date_to: str | None = None,
        within_days: int | None = None,
        installment_type: str | None = None,
    ) -> dict:
        """기간 내 선금/중도금/잔금 수금 예정 사업을 조회한다."""
        result = service.get_collection_due_projects(
            **source_args(),
            period=period,
            date_from=date_from,
            date_to=date_to,
            within_days=within_days,
            installment_type=installment_type,
        )
        return build_tool_response(
            type_="sales_collection_list",
            title="수금 예정 사업",
            message="조회 기간에 수금 예정인 사업 목록입니다.",
            data=_compact_projects(result, ["collection_schedules"]),
        )

    @tool
    def get_overdue_collection_projects(installment_type: str | None = None) -> dict:
        """예정일이 지났지만 수금일이 비어 있는 사업을 조회한다."""
        result = service.get_overdue_collection_projects(
            **source_args(), installment_type=installment_type
        )
        return build_tool_response(
            type_="sales_collection_list",
            title="수금 연체 사업",
            message="예정일이 지났지만 아직 수금되지 않은 사업 목록입니다.",
            data=_compact_projects(result, ["collection_schedules"]),
        )

    @tool
    def get_unpaid_advance_projects() -> dict:
        """선금이 아직 수금되지 않은 사업을 조회한다."""
        result = service.get_unpaid_installment_projects(
            **source_args(), installment_type="advance"
        )
        return build_tool_response(
            type_="sales_collection_list",
            title="선금 미수 사업",
            message="선금이 아직 수금되지 않은 사업 목록입니다.",
            data=_compact_projects(result, ["advance_due_date"]),
        )

    @tool
    def get_unpaid_balance_projects() -> dict:
        """잔금이 아직 수금되지 않은 사업을 조회한다."""
        result = service.get_unpaid_installment_projects(
            **source_args(), installment_type="balance"
        )
        return build_tool_response(
            type_="sales_collection_list",
            title="잔금 미수 사업",
            message="잔금이 아직 수금되지 않은 사업 목록입니다.",
            data=_compact_projects(result, ["balance_due_date"]),
        )

    @tool
    def get_expected_revenue(
        period: str | None = "this_month",
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict:
        """기간 내 아직 수금되지 않은 예정 수금액을 계산한다."""
        result = service.get_expected_revenue(
            **source_args(),
            period=period,
            date_from=date_from,
            date_to=date_to,
        )
        scope = _scope_label(period, date_from, date_to, None)
        expected_revenue = result.get("expected_revenue")
        result["answer"] = {
            "label": f"{scope} 예상 수금액",
            "field": "expected_revenue",
            "value": expected_revenue,
            "value_type": "money",
            "formatted_value": (
                f"{float(expected_revenue):,.0f}원"
                if expected_revenue is not None
                else "0원"
            ),
        }
        return build_tool_response(
            type_="sales_amount_summary",
            title="예상 수금액",
            message=f"{scope} 예상 수금액은 {result['answer']['formatted_value']}입니다.",
            data=_compact_projects(result, ["collection_schedules"]),
        )

    @tool
    def get_revenue_by_manager(
        metric: str = "business_amount",
        period: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict:
        """담당자별 사업금액 또는 예상 수금액 순위를 집계한다."""
        result = service.get_revenue_by_manager(
            **source_args(),
            metric=metric,
            period=period,
            date_from=date_from,
            date_to=date_to,
        )
        return build_tool_response(
            type_="sales_ranking",
            title="담당자별 순위",
            message="담당자 기준 집계 결과입니다.",
            data=result,
        )

    @tool
    def get_revenue_by_department() -> dict:
        """부서별 사업 건수와 사업금액 합계를 집계한다."""
        result = service.get_revenue_by_department(**source_args())
        return build_tool_response(
            type_="sales_group_summary",
            title="부서별 매출 현황",
            message="부서 기준 집계 결과입니다.",
            data=result,
        )

    @tool
    def get_sales_group_summary(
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
    ) -> dict:
        """부서, 담당자, 상태, 날짜 기준으로 필터된 사업을 묶어서 요약한다."""
        result = service.get_sales_group_summary(
            **source_args(),
            group_by=group_by,
            group_date_field=group_date_field,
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
        scope = _summary_scope_text(result.get("filters"))
        group_scope = _group_scope_text(result.get("group_by"), result.get("group_date_field"))
        return build_tool_response(
            type_="sales_group_summary",
            title=f"{group_scope} 영업 현황",
            message=f"{scope}을 {group_scope} 기준으로 묶은 결과입니다.",
            data=result,
        )

    @tool
    def get_project_end_due_projects(
        period: str | None = "this_month",
        date_from: str | None = None,
        date_to: str | None = None,
        within_days: int | None = None,
    ) -> dict:
        """프로젝트 종료 예정 사업을 조회한다."""
        result = due_result("project_end_date", period, date_from, date_to, within_days)
        return build_tool_response(
            type_="sales_project_list",
            title="프로젝트 종료 예정",
            message="조회 기간의 프로젝트 종료 예정 사업 목록입니다.",
            data=_compact_projects(result, ["project_end_date", "sales_stage"]),
        )

    @tool
    def get_sales_project_detail(project_id: str) -> dict:
        """사업 ID로 특정 사업의 상세 정보를 조회한다."""
        result = service.get_sales_project_detail(**source_args(), project_id=project_id)
        if result.get("project"):
            result["project"] = _compact_project(result["project"])
        return build_tool_response(
            type_="sales_project_detail",
            title="사업 상세 정보",
            message="요청한 사업의 상세 정보입니다.",
            data=result,
        )

    @tool
    def resolve_sales_project(
        project_name: str,
        requested_fields: list[str] | None = None,
        project_id: str | None = None,
        candidate_limit: int = 5,
    ) -> dict:
        """사업명을 실제 Lists 사업명과 대조해 단일 사업 또는 유사 후보를 찾는다."""
        return service.resolve_sales_project(
            **source_args(),
            project_name=project_name,
            requested_fields=requested_fields,
            project_id=project_id,
            candidate_limit=candidate_limit,
        )

    @tool
    def query_sales_projects(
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
        highlight_fields: list[str] | None = None,
        recommended_fields: list[str] | None = None,
        baseline_fields: list[str] | None = None,
        sort_field: str | None = None,
        sort_direction: str | None = None,
        top: int | None = None,
    ) -> dict:
        """키워드와 구조화된 영업 필터를 함께 적용해 사업 목록을 조회한다."""
        result = service.query_sales_projects(
            **source_args(),
            keyword=keyword,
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
            requested_fields=requested_fields,
            display_fields=display_fields,
            sort_field=sort_field,
            sort_direction=sort_direction,
            top=top,
        )
        highlights = [
            key
            for key, value in {
                "sales_stage": sales_stage,
                "contract_status": contract_status,
                "collection_status": collection_status,
                "inspection_status": inspection_status,
                "owner_name": owner_name,
                "department": department,
                "priority": priority,
                f"{installment_type}_due_date" if installment_type else "": installment_type,
                date_field or "": date_field,
                "business_amount": business_amount_min
                if business_amount_min is not None
                else business_amount_max,
            }.items()
            if key and value not in (None, "")
        ]
        if keyword not in (None, ""):
            highlights.append("project_name")
        for field in list(highlight_fields or requested_fields or []):
            if field and field not in highlights:
                highlights.append(field)

        title = "영업 사업 조회"
        message = (
            f"'{keyword}' 검색어와 선택한 조건을 함께 반영한 사업 목록입니다."
            if keyword not in (None, "")
            else "선택한 조건을 반영한 사업 목록입니다."
        )
        query_context = None
        if installment_type and uncollected_only:
            installment_label = INSTALLMENT_LABELS.get(installment_type, installment_type)
            title = f"{installment_label} 미수 사업"
            message = f"{installment_label} 예정일과 수금일 기준으로 아직 수금되지 않은 사업 목록입니다."
            highlights.extend(
                [
                    f"{installment_type}_due_date",
                    f"{installment_type}_collected_date",
                    f"{installment_type}_amount",
                ]
            )
            query_context = {
                "installment_type": installment_type,
                "uncollected_only": True,
            }

        return build_tool_response(
            type_="sales_project_list",
            title=title,
            message=message,
            data=_query_result_copy(
                result,
                highlights,
                list(display_fields or []),
                list(recommended_fields or []),
                list(baseline_fields or []),
                query_context,
            ),
        )

    @tool
    def search_sales_projects(keyword: str, top: int = 20) -> dict:
        """사업 ID, 사업명, 고객사, 담당자, 부서 등 키워드로 검색한다."""
        result = service.search_sales_projects(**source, keyword=keyword, top=top)
        return build_tool_response(
            type_="sales_project_list",
            title=f"검색 결과: {keyword}",
            message=f"'{keyword}' 검색 결과입니다.",
            data=_compact_projects(result, ["project_name"]),
        )

    @tool
    def filter_sales_projects(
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
    ) -> dict:
        """상태, 담당자, 부서, 날짜, 금액 조건을 모두 AND로 결합해 조회한다."""
        result = service.filter_sales_projects(
            **source_args(),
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
        highlights = [
            key
            for key, value in {
                "sales_stage": sales_stage,
                "contract_status": contract_status,
                "collection_status": collection_status,
                "inspection_status": inspection_status,
                "owner_name": owner_name,
                "department": department,
                "priority": priority,
                date_field or "": date_field,
                "business_amount": business_amount_min
                if business_amount_min is not None
                else business_amount_max,
            }.items()
            if key and value not in (None, "")
        ]
        return build_tool_response(
            type_="sales_project_list",
            title="영업 조건별 사업",
            message="선택한 조건을 모두 반영한 사업 목록입니다.",
            data=_compact_projects(result, highlights),
        )

    @tool
    def get_sales_recommendations(period: str = "this_month") -> dict:
        """연체 및 일정 기반 추천 업무를 제안한다."""
        result = service.get_sales_recommendations(**source_args(), period=period)
        return build_tool_response(
            type_="sales_recommendations",
            title="영업 추천 업무",
            message="현재 데이터 기준 후속 조치 추천입니다.",
            data=result,
        )

    return [
        get_sales_summary,
        get_projects_by_stage,
        get_bid_due_projects,
        get_proposal_due_projects,
        get_contract_due_projects,
        get_contract_amount_summary,
        get_collection_due_projects,
        get_overdue_collection_projects,
        get_unpaid_advance_projects,
        get_unpaid_balance_projects,
        get_expected_revenue,
        get_revenue_by_manager,
        get_revenue_by_department,
        get_sales_group_summary,
        get_project_end_due_projects,
        get_sales_project_detail,
        resolve_sales_project,
        query_sales_projects,
        search_sales_projects,
        filter_sales_projects,
        get_sales_recommendations,
    ]


def get_sales_tools(access_token: str):
    return create_sales_tools(access_token)
