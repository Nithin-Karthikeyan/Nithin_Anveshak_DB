from conftest import (
    BILLS_DB_ID,
    CONTRIBUTIONS_DB_ID,
    FakeNotionError,
    bill_page,
    contribution_page,
    member_page,
)
from notion_columns import BillsColumns, ContributorsColumns


# ---- GET /api/members ----


# client and fake_notion args are passed from fixtures defined in conftest.py
# client is a TestClient from FastAPI
def test_members_success(client, fake_notion):
    # Creats a fake notion page with member id and names
    fake_notion.member_pages = [
        member_page("mem-1", "Alice"),
        member_page("mem-2", "Bob"),
        {"id": "mem-3", "properties": {"Name": {"title": []}}},
    ]
    # Sends a GET request
    res = client.get("/api/members")
    # Assert that the get request is valid
    assert res.status_code == 200
    assert res.json() == [
        {"id": "mem-1", "name": "Alice"},
        {"id": "mem-2", "name": "Bob"},
        {"id": "mem-3", "name": "Unnamed"},
    ]


def test_members_notion_error(client, fake_notion):
    fake_notion.error = FakeNotionError("token expired", code="unauthorized", status=401)

    res = client.get("/api/members")

    assert res.status_code == 500
    assert res.json() == {"error": "token expired", "code": "unauthorized", "status": 401}


# ---- POST /api/create-bill ----


def test_create_bill_success(client, fake_notion):
    fake_notion.created_page_id = "bill-abc"

    res = client.post(
        "/api/create-bill",
        json={
            "image_url": "https://img.example.com/bill.png",
            "invoice_number": "INV-2024-001",
            "date": "2024-01-15",
            "total_amount": 1500.0,
            "description": "CAC26 Elec Comps",
            "gst": True,
        },
    )

    assert res.status_code == 200
    assert res.json() == {"billId": "bill-abc"}

    create = fake_notion.calls["create"]
    assert len(create) == 1
    assert create[0]["parent"] == {"database_id": BILLS_DB_ID}
    props = create[0]["properties"]
    assert props[BillsColumns.INVOICE_NO] == {"title": [{"text": {"content": "INV-2024-001"}}]}
    assert props[BillsColumns.GST] == {"checkbox": True}
    assert props[BillsColumns.LINK] == {"url": "https://img.example.com/bill.png"}
    assert props[BillsColumns.DATE] == {"date": {"start": "2024-01-15"}}
    assert props[BillsColumns.TOTAL_AMOUNT] == {"number": 1500.0}
    assert props[BillsColumns.DESCRIPTION] == {
        "rich_text": [{"text": {"content": "CAC26 Elec Comps"}}]
    }


def test_create_bill_omits_optional_fields(client, fake_notion):
    res = client.post(
        "/api/create-bill",
        json={
            "image_url": "",
            "invoice_number": "INV-2",
            "date": "",
            "total_amount": 0.0,
            "description": "",
            "gst": False,
        },
    )

    assert res.status_code == 200
    props = fake_notion.calls["create"][0]["properties"]
    assert props[BillsColumns.GST] == {"checkbox": False}
    assert BillsColumns.LINK not in props
    assert BillsColumns.DATE not in props
    assert BillsColumns.DESCRIPTION not in props
    assert props[BillsColumns.TOTAL_AMOUNT] == {"number": 0.0}


def test_create_bill_missing_required_fields(client, fake_notion):
    res = client.post(
        "/api/create-bill",
        json={"image_url": "https://x/y.png", "invoice_number": "INV-3"},
    )

    assert res.status_code == 422
    assert fake_notion.calls["create"] == []


def test_create_bill_wrong_type(client, fake_notion):
    res = client.post(
        "/api/create-bill",
        json={
            "image_url": "https://x/y.png",
            "invoice_number": "INV-4",
            "total_amount": "not-a-number",
        },
    )

    assert res.status_code == 422
    assert fake_notion.calls["create"] == []


def test_create_bill_notion_error(client, fake_notion):
    fake_notion.error = FakeNotionError("boom", body='{"code": "validation_error"}')

    res = client.post(
        "/api/create-bill",
        json={
            "image_url": "https://x/y.png",
            "invoice_number": "INV-5",
            "date": "2024-01-15",
            "total_amount": 10.0,
        },
    )

    assert res.status_code == 500
    assert res.json() == {
        "error": "Failed to create bill",
        "details": '{"code": "validation_error"}',
    }


# ---- POST /api/add-contributors ----


def test_add_contributors_success(client, fake_notion):
    fake_notion.bill_pages = [bill_page("bill-abc", "INV-2024-001")]
    fake_notion.member_pages = [member_page("mem-1", "Alice")]

    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2024-001",
            "contributors": [{"name": "Alice", "amount": 1500.0}],
        },
    )

    assert res.status_code == 200
    assert res.json() == {
        "success": True,
        "billPageId": "bill-abc",
        "created": [{"name": "Alice", "contributionId": "created-page-id"}],
    }

    create = fake_notion.calls["create"]
    assert len(create) == 1
    assert create[0]["parent"] == {"database_id": CONTRIBUTIONS_DB_ID}
    props = create[0]["properties"]
    assert props[ContributorsColumns.BILL] == {"relation": [{"id": "bill-abc"}]}
    assert props[ContributorsColumns.CONTRIBUTOR] == {"relation": [{"id": "mem-1"}]}
    assert props[ContributorsColumns.AMOUNT] == {"number": 1500.0}
    assert props[ContributorsColumns.SERIAL_NO] == {"title": [{"text": {"content": "Alice"}}]}


def test_add_contributors_missing_name_or_amount(client, fake_notion):
    fake_notion.bill_pages = [bill_page("bill-abc", "INV-2024-001")]

    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2024-001",
            "contributors": [{"name": "", "amount": None}],
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["created"] == []
    assert data["errors"] == [{"name": "", "reason": "Missing name or amount"}]


def test_add_contributors_zero_amount(client, fake_notion):
    fake_notion.bill_pages = [bill_page("bill-abc", "INV-2024-001")]

    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2024-001",
            "contributors": [{"name": "Alice", "amount": 0}],
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["created"] == []
    assert data["errors"] == [{"name": "Alice", "reason": "Amount must be greater than 0"}]
    assert fake_notion.calls["create"] == []


def test_add_contributors_negative_amount(client, fake_notion):
    fake_notion.bill_pages = [bill_page("bill-abc", "INV-2024-001")]

    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2024-001",
            "contributors": [{"name": "Alice", "amount": -5}],
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["created"] == []
    assert data["errors"] == [{"name": "Alice", "reason": "Amount must be greater than 0"}]
    assert fake_notion.calls["create"] == []


def test_add_contributors_member_not_found(client, fake_notion):
    fake_notion.bill_pages = [bill_page("bill-abc", "INV-2024-001")]

    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2024-001",
            "contributors": [{"name": "Ghost", "amount": 10.0}],
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["errors"] == [{"name": "Ghost", "reason": 'Member "Ghost" not found in Members DB'}]


def test_add_contributors_bill_not_found(client, fake_notion):
    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-MISSING",
            "contributors": [{"name": "Alice", "amount": 10.0}],
        },
    )

    assert res.status_code == 404
    assert res.json() == {"error": 'No bill found with Invoice No. "INV-MISSING"'}


def test_add_contributors_empty_body(client, fake_notion):
    res = client.post(
        "/api/add-contributors",
        json={"invoice_number": "INV-2024-001", "contributors": []},
    )

    assert res.status_code == 400
    assert res.json() == {"error": "invoice_number and contributors[] are required"}


def test_add_contributors_notion_error(client, fake_notion):
    fake_notion.bill_pages = [bill_page("bill-abc", "INV-2024-001")]
    fake_notion.error = FakeNotionError("rate limited", status=429)

    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2024-001",
            "contributors": [{"name": "Alice", "amount": 10.0}],
        },
    )

    assert res.status_code == 500
    assert res.json() == {"error": "rate limited"}


# ---- DELETE /api/bills/{bill_id} ----


def test_delete_bill_archives_page(client, fake_notion):
    res = client.delete("/api/bills/bill-xyz")

    assert res.status_code == 200
    assert res.json() == {"success": True, "billId": "bill-xyz"}
    assert fake_notion.calls["update"] == [{"page_id": "bill-xyz", "archived": True}]


def test_delete_bill_notion_error(client, fake_notion):
    fake_notion.error = FakeNotionError("page not found", code="object_not_found")

    res = client.delete("/api/bills/bill-xyz")

    assert res.status_code == 500
    assert res.json() == {"error": "page not found"}


# ---- Full submission flow (mirrors static/app.js handleSubmit) ----


def test_submission_flow_rollback_when_contributors_fail(client, fake_notion):
    fake_notion.created_page_id = "bill-xyz"
    fake_notion.bill_pages = [bill_page("bill-xyz", "INV-2024-042")]
    fake_notion.member_pages = [member_page("mem-1", "Alice")]

    create_res = client.post(
        "/api/create-bill",
        json={
            "image_url": "https://res.cloudinary.com/bill.png",
            "invoice_number": "INV-2024-042",
            "date": "2024-06-01",
            "total_amount": 500.0,
            "description": "Team lunch",
            "gst": False,
        },
    )
    assert create_res.status_code == 200
    bill_id = create_res.json()["billId"]
    assert bill_id == "bill-xyz"

    contributor_res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2024-042",
            "contributors": [
                {"name": "Alice", "amount": 300.0},
                {"name": "Not-a-Member", "amount": 200.0},
            ],
        },
    )
    assert contributor_res.status_code == 200
    assert contributor_res.json()["errors"] == [
        {"name": "Not-a-Member", "reason": 'Member "Not-a-Member" not found in Members DB'}
    ]

    rollback_res = client.delete(f"/api/bills/{bill_id}")
    assert rollback_res.status_code == 200
    assert rollback_res.json() == {"success": True, "billId": bill_id}

    assert fake_notion.calls["update"] == [{"page_id": "bill-xyz", "archived": True}]
    assert [c["parent"]["database_id"] for c in fake_notion.calls["create"]] == [
        BILLS_DB_ID,
        CONTRIBUTIONS_DB_ID,
    ]


# ---- GET /api/bills ----


def test_get_bills_joins_contributors_and_sorts_newest_first(client, fake_notion):
    fake_notion.member_pages = [
        member_page("mem-1", "Alice"),
        member_page("mem-2", "Bob"),
    ]
    fake_notion.bill_pages = [
        bill_page(
            "bill-1",
            "INV-001",
            date="2024-01-10",
            total_amount=500.0,
            description="Robu sensors",
            gst=True,
            link="https://img.example.com/1.png",
        ),
        bill_page(
            "bill-2",
            "INV-002",
            date="2024-02-20",
            total_amount=1200.0,
            description="PCB fab",
            gst=False,
            link="https://img.example.com/2.pdf",
        ),
    ]
    fake_notion.contribution_pages = [
        contribution_page("c-1", "bill-1", "mem-1", 300.0, "Alice"),
        contribution_page("c-2", "bill-1", "mem-2", 200.0, "Bob"),
        contribution_page("c-3", "bill-2", "mem-1", 1200.0, "Alice"),
    ]

    res = client.get("/api/bills")

    assert res.status_code == 200
    assert res.json() == [
        {
            "id": "bill-2",
            "invoice_number": "INV-002",
            "date": "2024-02-20",
            "total_amount": 1200.0,
            "description": "PCB fab",
            "gst": False,
            "link": "https://img.example.com/2.pdf",
            "contributors": [{"name": "Alice", "amount": 1200.0}],
        },
        {
            "id": "bill-1",
            "invoice_number": "INV-001",
            "date": "2024-01-10",
            "total_amount": 500.0,
            "description": "Robu sensors",
            "gst": True,
            "link": "https://img.example.com/1.png",
            "contributors": [
                {"name": "Alice", "amount": 300.0},
                {"name": "Bob", "amount": 200.0},
            ],
        },
    ]


def test_get_bills_handles_pagination_and_missing_optional_fields(client, fake_notion):
    fake_notion.page_size = 1
    fake_notion.member_pages = [member_page("mem-1", "Alice")]
    fake_notion.bill_pages = [
        bill_page("bill-1", "INV-1", date="2024-01-01", total_amount=100.0),
        bill_page("bill-2", "INV-2"),
    ]
    fake_notion.contribution_pages = [
        contribution_page("c-1", "bill-1", None, 100.0, serial_no="Fallback Name"),
    ]

    res = client.get("/api/bills")

    assert res.status_code == 200
    data = res.json()
    assert len(data) == 2
    assert data[0]["invoice_number"] == "INV-1"
    assert data[0]["contributors"] == [{"name": "Fallback Name", "amount": 100.0}]
    assert data[1] == {
        "id": "bill-2",
        "invoice_number": "INV-2",
        "date": "",
        "total_amount": 0.0,
        "description": "",
        "gst": False,
        "link": "",
        "contributors": [],
    }


def test_get_bills_notion_error(client, fake_notion):
    fake_notion.error = FakeNotionError("token expired", code="unauthorized", status=401)

    res = client.get("/api/bills")

    assert res.status_code == 500
    assert res.json() == {"error": "token expired", "code": "unauthorized", "status": 401}


def test_add_contributors_multiple_creates_one_row_per_contributor(client, fake_notion):
    fake_notion.bill_pages = [bill_page("bill-multi", "INV-2026-102")]
    fake_notion.member_pages = [
        member_page("mem-1", "Meera Iyer"),
        member_page("mem-2", "Diya Nair"),
        member_page("mem-3", "Rohan Verma"),
    ]

    res = client.post(
        "/api/add-contributors",
        json={
            "invoice_number": "INV-2026-102",
            "contributors": [
                {"name": "Meera Iyer", "amount": 600.0},
                {"name": "Diya Nair", "amount": 600.0},
                {"name": "Rohan Verma", "amount": 600.0},
            ],
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert len(data["created"]) == 3
    assert "errors" not in data

    creates = fake_notion.calls["create"]
    assert len(creates) == 3
    for call, expected_mem_id, expected_name in zip(
        creates,
        ["mem-1", "mem-2", "mem-3"],
        ["Meera Iyer", "Diya Nair", "Rohan Verma"],
    ):
        assert call["parent"] == {"database_id": CONTRIBUTIONS_DB_ID}
        props = call["properties"]
        assert props[ContributorsColumns.BILL] == {"relation": [{"id": "bill-multi"}]}
        assert props[ContributorsColumns.CONTRIBUTOR] == {"relation": [{"id": expected_mem_id}]}
        assert props[ContributorsColumns.AMOUNT] == {"number": 600.0}
        assert props[ContributorsColumns.SERIAL_NO] == {
            "title": [{"text": {"content": expected_name}}]
        }


def test_get_bills_multiple_contributor_rows_and_ignores_unlinked(client, fake_notion):
    fake_notion.member_pages = [
        member_page("mem-1", "Aarav Sharma"),
        member_page("mem-2", "Karthik Rao"),
        member_page("mem-3", "Meera Iyer"),
    ]
    fake_notion.bill_pages = [
        bill_page(
            "bill-105",
            "INV-2026-105",
            date="2026-09-18",
            total_amount=7000.0,
            description="LiPo 6S Battery Pack",
            gst=True,
        ),
    ]
    fake_notion.contribution_pages = [
        contribution_page("c-1", "bill-105", "mem-1", 2500.0, "Aarav Sharma"),
        contribution_page("c-2", "bill-105", "mem-2", 2000.0, "Karthik Rao"),
        contribution_page("c-3", "bill-105", "mem-3", 2500.0, "Meera Iyer"),
        contribution_page("c-orphan", None, "mem-1", 999.0, "Aarav Sharma"),
    ]

    res = client.get("/api/bills")

    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["total_amount"] == 7000.0
    assert data[0]["contributors"] == [
        {"name": "Aarav Sharma", "amount": 2500.0},
        {"name": "Karthik Rao", "amount": 2000.0},
        {"name": "Meera Iyer", "amount": 2500.0},
    ]


def test_get_bills_defensive_multi_member_contribution_row(client, fake_notion):
    fake_notion.member_pages = [
        member_page("mem-1", "Rohan Verma"),
        member_page("mem-2", "Diya Nair"),
        member_page("mem-3", "Meera Iyer"),
    ]
    fake_notion.bill_pages = [
        bill_page("bill-legacy", "INV-LEGACY", date="2026-12-01", total_amount=100.0),
    ]
    fake_notion.contribution_pages = [
        {
            "id": "c-legacy",
            "properties": {
                ContributorsColumns.BILL: {"relation": [{"id": "bill-legacy"}]},
                ContributorsColumns.CONTRIBUTOR: {
                    "relation": [{"id": "mem-1"}, {"id": "mem-2"}, {"id": "mem-3"}]
                },
                ContributorsColumns.AMOUNT: {"number": 100.0},
                ContributorsColumns.SERIAL_NO: {"title": [{"text": {"content": "INV-LEGACY"}}]},
            },
        }
    ]

    res = client.get("/api/bills")

    assert res.status_code == 200
    contributors = res.json()[0]["contributors"]
    assert contributors == [
        {"name": "Rohan Verma", "amount": 33.33},
        {"name": "Diya Nair", "amount": 33.33},
        {"name": "Meera Iyer", "amount": 33.34},
    ]
    assert round(sum(c["amount"] for c in contributors), 2) == 100.0


# ---- Static frontend serving ----


def test_index_served(client):
    res = client.get("/")

    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "Anveshak DB" in res.text
    assert "Total Bill Amt" in res.text
    assert "Contributor Split" in res.text
    assert 'id="bill-detail-modal"' in res.text


def test_built_css_served(client):
    res = client.get("/app.css")

    assert res.status_code == 200
    assert "text/css" in res.headers["content-type"]
