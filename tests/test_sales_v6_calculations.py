from app.sales.sales_service import SalesService


def test_installment_amounts_and_collection_statuses():
    service = SalesService("test-token")
    project = service._enrich_project(
        {
            "project_id": "PRJ-1",
            "business_amount": 100_000_000,
            "advance_rate": 30,
            "interim_rate": 40,
            "balance_rate": 30,
            "advance_due_date": "2026-06-01",
            "advance_collected_date": "2026-06-02",
            "interim_due_date": "2026-06-10",
            "balance_due_date": "2099-12-31",
        }
    )

    assert project["advance_amount"] == 30_000_000
    assert project["interim_amount"] == 40_000_000
    assert project["balance_amount"] == 30_000_000
    assert project["uncollected_amount"] == 70_000_000
    assert project["collection_schedules"][0]["status"] == "수금완료"
    assert project["collection_schedules"][1]["status"] == "연체"
    assert project["collection_schedules"][2]["status"] == "수금예정"


def test_collection_match_uses_due_date_and_empty_collection_date():
    service = SalesService("test-token")
    projects = [
        service._enrich_project(
            {
                "project_id": "PRJ-1",
                "business_amount": 10_000_000,
                "advance_rate": 100,
                "advance_due_date": "2026-07-10",
            }
        ),
        service._enrich_project(
            {
                "project_id": "PRJ-2",
                "business_amount": 20_000_000,
                "advance_rate": 100,
                "advance_due_date": "2026-07-10",
                "advance_collected_date": "2026-07-09",
            }
        ),
    ]

    matched = service._collection_matches(
        projects,
        service._parse_date("2026-07-01"),
        service._parse_date("2026-07-31"),
    )

    assert [project["project_id"] for project in matched] == ["PRJ-1"]
    assert service._matched_amount(matched) == 10_000_000
