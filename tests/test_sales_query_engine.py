from datetime import date

from app.sales.sales_service import SalesService


def test_query_sales_projects_combines_keyword_and_structured_filters():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "SALES-1",
            "project_name": "AI 보안 대시보드",
            "customer_name": "미래시스템",
            "owner_name": "박대리",
            "department": "영업1팀",
            "project_type": "구축",
            "memo": "핵심 AI 사업",
            "sales_stage": "수행중",
            "contract_status": "진행중",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "priority": "높음",
            "contract_due_date": "2026-06-27",
            "business_amount": 97000000,
        },
        {
            "project_id": "SALES-2",
            "project_name": "AI 데이터 플랫폼",
            "customer_name": "코어테크",
            "owner_name": "정매니저",
            "department": "영업2팀",
            "project_type": "PoC",
            "memo": "AI 키워드는 있지만 담당자 다름",
            "sales_stage": "협상",
            "contract_status": "예정",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "priority": "보통",
            "contract_due_date": "2026-06-30",
            "business_amount": 13000000,
        },
    ]

    result = service.query_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        keyword="AI",
        owner_name="박대리",
        contract_status="진행중",
        top=20,
    )

    assert result["count"] == 1
    assert result["projects"][0]["project_id"] == "SALES-1"
    assert result["filters"]["owner_name"] == "박대리"
    assert result["filters"]["contract_status"] == "진행중"
    assert result["keyword"] == "AI"
    assert result["returned_count"] == 1
    assert result["total_business_amount"] == 97000000
    assert result["average_business_amount"] == 97000000
    assert result["max_business_amount"] == 97000000
    assert result["owner_counts"] == {"박대리": 1}


def test_filter_sales_projects_still_applies_and_logic():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "A",
            "project_name": "프로젝트 A",
            "sales_stage": "수행중",
            "contract_status": "진행중",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "owner_name": "박대리",
            "department": "영업1팀",
            "priority": "높음",
            "contract_due_date": "2026-06-27",
            "business_amount": 100,
        },
        {
            "project_id": "B",
            "project_name": "프로젝트 B",
            "sales_stage": "수행중",
            "contract_status": "예정",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "owner_name": "박대리",
            "department": "영업1팀",
            "priority": "높음",
            "contract_due_date": "2026-06-27",
            "business_amount": 100,
        },
    ]

    result = service.filter_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        sales_stage="수행중",
        contract_status="진행중",
        owner_name="박대리",
        top=20,
    )

    assert result["count"] == 1
    assert result["projects"][0]["project_id"] == "A"


def test_query_sales_projects_filters_unpaid_advance_projects():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "ADV-1",
            "project_name": "선금 미수 사업",
            "owner_name": "김대리",
            "department": "영업1팀",
            "project_type": "구축",
            "memo": "",
            "sales_stage": "수행중",
            "contract_status": "진행중",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "priority": "높음",
            "business_amount": 100000000,
            "advance_rate": 30,
            "advance_due_date": "2026-06-20",
            "advance_collected_date": None,
        },
        {
            "project_id": "ADV-2",
            "project_name": "선금 수금 완료 사업",
            "owner_name": "김대리",
            "department": "영업1팀",
            "project_type": "구축",
            "memo": "",
            "sales_stage": "수행중",
            "contract_status": "진행중",
            "collection_status": "수금완료",
            "inspection_status": "미검수",
            "priority": "높음",
            "business_amount": 120000000,
            "advance_rate": 30,
            "advance_due_date": "2026-06-20",
            "advance_collected_date": "2026-06-18",
        },
        {
            "project_id": "ADV-3",
            "project_name": "선금 없는 사업",
            "owner_name": "김대리",
            "department": "영업1팀",
            "project_type": "구축",
            "memo": "",
            "sales_stage": "수행중",
            "contract_status": "진행중",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "priority": "높음",
            "business_amount": 90000000,
            "advance_rate": 0,
            "advance_due_date": None,
            "advance_collected_date": None,
        },
    ]

    result = service.query_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        installment_type="advance",
        uncollected_only=True,
        top=20,
    )

    assert result["count"] == 1
    assert result["projects"][0]["project_id"] == "ADV-1"
    assert result["filters"]["installment_type"] == "advance"
    assert result["filters"]["uncollected_only"] is True


def test_query_sales_projects_sorts_desc_when_requested():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "A",
            "project_name": "프로젝트 A",
            "contract_status": "완료",
            "contract_date": "2026-06-10",
            "business_amount": 100,
        },
        {
            "project_id": "B",
            "project_name": "프로젝트 B",
            "contract_status": "완료",
            "contract_date": "2026-06-30",
            "business_amount": 200,
        },
    ]

    result = service.query_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        contract_status="완료",
        date_field="contract_date",
        sort_direction="desc",
        top=5,
    )

    assert [project["project_id"] for project in result["projects"]] == ["B", "A"]
    assert result["sort_direction"] == "desc"


def test_query_sales_projects_top_does_not_backfill_out_of_date_range():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "JUL-1",
            "project_name": "July project 1",
            "contract_date": "2026-07-01",
            "business_amount": 100,
        },
        {
            "project_id": "JUL-2",
            "project_name": "July project 2",
            "contract_date": "2026-07-01",
            "business_amount": 200,
        },
        {
            "project_id": "SEP-1",
            "project_name": "September project",
            "contract_date": "2026-09-01",
            "business_amount": 300,
        },
    ]

    result = service.query_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        date_field="contract_date",
        date_from="2026-07-01",
        date_to="2026-07-01",
        sort_direction="desc",
        top=5,
    )

    assert result["count"] == 2
    assert result["returned_count"] == 2
    assert [project["project_id"] for project in result["projects"]] == ["JUL-1", "JUL-2"]
    assert result["filters"]["date_from"] == "2026-07-01"
    assert result["filters"]["date_to"] == "2026-07-01"


def test_query_sales_projects_can_filter_by_date_and_sort_by_business_amount():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "LOW",
            "project_name": "Low amount",
            "proposal_due_date": "2026-07-06",
            "business_amount": 100,
        },
        {
            "project_id": "HIGH",
            "project_name": "High amount",
            "proposal_due_date": "2026-07-07",
            "business_amount": 300,
        },
        {
            "project_id": "OUT",
            "project_name": "Out of range",
            "proposal_due_date": "2026-07-20",
            "business_amount": 999,
        },
    ]

    result = service.query_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        date_field="proposal_due_date",
        date_from="2026-07-06",
        date_to="2026-07-12",
        sort_field="business_amount",
        sort_direction="desc",
        top=10,
    )

    assert [project["project_id"] for project in result["projects"]] == ["HIGH", "LOW"]
    assert result["sort_field"] == "business_amount"
    assert result["filters"]["date_field"] == "proposal_due_date"


def test_query_sales_projects_can_sort_by_date_field():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "LATE",
            "project_name": "Late proposal",
            "proposal_due_date": "2026-07-09",
            "business_amount": 100,
        },
        {
            "project_id": "EARLY",
            "project_name": "Early proposal",
            "proposal_due_date": "2026-07-04",
            "business_amount": 300,
        },
    ]

    result = service.query_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        sort_field="proposal_due_date",
        sort_direction="asc",
        top=10,
    )

    assert [project["project_id"] for project in result["projects"]] == ["EARLY", "LATE"]
    assert result["sort_field"] == "proposal_due_date"


def test_query_sales_projects_returns_all_matches_when_top_is_not_set():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": f"PROJECT-{index:02d}",
            "project_name": f"Project {index:02d}",
            "business_amount": index,
        }
        for index in range(12)
    ]

    result = service.query_sales_projects(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
    )

    assert result["count"] == 12
    assert result["returned_count"] == 12
    assert len(result["projects"]) == 12


def test_get_sales_summary_supports_balance_amount_metric():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "A",
            "project_name": "A",
            "business_amount": 100,
            "balance_amount": 40,
            "uncollected_amount": 0,
            "collection_schedules": [],
        },
        {
            "project_id": "B",
            "project_name": "B",
            "business_amount": 200,
            "balance_amount": 70,
            "uncollected_amount": 0,
            "collection_schedules": [],
        },
    ]

    result = service.get_sales_summary(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        metric="balance_amount",
        aggregation="sum",
    )

    assert result["total_balance_amount"] == 110
    assert result["metric_summary"]["metric"] == "balance_amount"
    assert result["metric_summary"]["value"] == 110


def test_resolve_sales_project_exact_and_fuzzy_candidates():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "SALES-1",
            "project_name": "서울시설공단 유지보수사업",
            "customer_name": "서울시설공단",
            "owner_name": "김대리",
            "business_amount": 100000000,
        },
        {
            "project_id": "SALES-2",
            "project_name": "서울시설공단 통합관제사업",
            "customer_name": "서울시설공단",
            "owner_name": "이대리",
            "business_amount": 200000000,
        },
    ]

    exact = service.resolve_sales_project(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        project_name="서울시설공단 유지보수사업",
        requested_fields=["business_amount"],
    )
    fuzzy = service.resolve_sales_project(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        project_name="서울시설공단 사업",
        requested_fields=["business_amount"],
    )

    assert exact["status"] == "matched"
    assert exact["project"]["project_id"] == "SALES-1"
    assert fuzzy["status"] == "ambiguous"
    assert len(fuzzy["candidates"]) == 2


def test_resolve_sales_project_ignores_low_similarity_candidates():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "SALES-1",
            "project_name": "제일물산 SI 사업 122",
            "customer_name": "제일물산",
            "owner_name": "정도현",
        },
        {
            "project_id": "SALES-2",
            "project_name": "한빛은행 SI 사업 243",
            "customer_name": "한빛은행",
            "owner_name": "박지훈",
        },
    ]

    result = service.resolve_sales_project(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        project_name="3일내로",
        requested_fields=["bid_due_date"],
    )

    assert result["status"] == "not_found"
    assert result["candidates"] == []


def test_get_sales_summary_supports_date_and_amount_filters():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "A",
            "project_name": "프로젝트 A",
            "sales_stage": "수행중",
            "contract_status": "진행중",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "owner_name": "박대리",
            "department": "영업1팀",
            "priority": "높음",
            "contract_due_date": "2026-06-27",
            "business_amount": 100000000,
            "uncollected_amount": 50000000,
        },
        {
            "project_id": "B",
            "project_name": "프로젝트 B",
            "sales_stage": "수행중",
            "contract_status": "진행중",
            "collection_status": "수금전",
            "inspection_status": "미검수",
            "owner_name": "박대리",
            "department": "영업1팀",
            "priority": "높음",
            "contract_due_date": "2026-08-01",
            "business_amount": 30000000,
            "uncollected_amount": 10000000,
        },
    ]

    result = service.get_sales_summary(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        date_field="contract_due_date",
        date_from="2026-06-01",
        date_to="2026-06-30",
        business_amount_min=50000000,
        top=20,
    )

    assert result["total_projects"] == 1
    assert result["total_business_amount"] == 100000000
    assert result["filters"]["date_field"] == "contract_due_date"
    assert result["filters"]["date_from"] == "2026-06-01"
    assert result["filters"]["date_to"] == "2026-06-30"
    assert result["filters"]["business_amount_min"] == 50000000


def test_get_sales_group_summary_groups_filtered_projects():
    service = SalesService("test-token")
    service._projects = lambda *args, **kwargs: [
        {
            "project_id": "A",
            "project_name": "프로젝트 A",
            "sales_stage": "진행중",
            "contract_status": "진행중",
            "collection_status": "미수",
            "inspection_status": "미검수",
            "owner_name": "홍길동",
            "department": "영업1팀",
            "priority": "높음",
            "contract_due_date": "2026-06-27",
            "business_amount": 100000000,
            "uncollected_amount": 50000000,
        },
        {
            "project_id": "B",
            "project_name": "프로젝트 B",
            "sales_stage": "진행중",
            "contract_status": "진행중",
            "collection_status": "미수",
            "inspection_status": "미검수",
            "owner_name": "홍길동",
            "department": "영업1팀",
            "priority": "높음",
            "contract_due_date": "2026-06-29",
            "business_amount": 30000000,
            "uncollected_amount": 10000000,
        },
        {
            "project_id": "C",
            "project_name": "프로젝트 C",
            "sales_stage": "진행중",
            "contract_status": "진행중",
            "collection_status": "미수",
            "inspection_status": "미검수",
            "owner_name": "이영희",
            "department": "영업2팀",
            "priority": "보통",
            "contract_due_date": "2026-06-29",
            "business_amount": 20000000,
            "uncollected_amount": 5000000,
        },
    ]

    result = service.get_sales_group_summary(
        hostname="host",
        site_path="/sites/AI",
        list_name="List",
        group_by="department",
        sales_stage="진행중",
        period="this_month",
        top=20,
    )

    assert result["total_projects"] == 3
    assert result["group_by"] == "department"
    assert len(result["groups"]) == 2
    assert result["groups"][0]["group"] == "영업1팀"


def test_resolve_range_supports_month_and_quarter_periods():
    service = object.__new__(SalesService)
    service._today = lambda: date(2026, 6, 24)

    assert service._resolve_range(period="this_month") == (
        date(2026, 6, 1),
        date(2026, 6, 30),
    )
    assert service._resolve_range(period="last_month") == (
        date(2026, 5, 1),
        date(2026, 5, 31),
    )
    assert service._resolve_range(period="this_quarter") == (
        date(2026, 4, 1),
        date(2026, 6, 30),
    )
    assert service._resolve_range(period="last_quarter") == (
        date(2026, 1, 1),
        date(2026, 3, 31),
    )
