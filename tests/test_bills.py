def test_create_list_and_duplicate_bill(client, auth):
    headers = auth()
    created = client.post(
        "/api/v1/bills",
        headers=headers,
        json={"billing_month": "2026-01", "units": 250, "amount_paid": 6500},
    )
    assert created.status_code == 201
    bill = created.json()
    assert bill["billing_month"] == "2026-01"
    assert bill["is_confirmed"] is False

    dup = client.post(
        "/api/v1/bills",
        headers=headers,
        json={"billing_month": "2026-01", "units": 260},
    )
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "duplicate_month"

    client.post("/api/v1/bills", headers=headers, json={"billing_month": "2026-02", "units": 280})
    listing = client.get("/api/v1/bills", headers=headers)
    assert listing.status_code == 200
    months = [b["billing_month"] for b in listing.json()]
    assert months == ["2026-02", "2026-01"]


def test_bill_validation(client, auth):
    headers = auth()
    bad_month = client.post(
        "/api/v1/bills", headers=headers, json={"billing_month": "2026-13", "units": 100}
    )
    assert bad_month.status_code == 422
    negative = client.post(
        "/api/v1/bills", headers=headers, json={"billing_month": "2026-03", "units": -5}
    )
    assert negative.status_code == 422


def test_bills_are_isolated_between_users(client, auth):
    first = auth()
    second = auth()
    client.post("/api/v1/bills", headers=first, json={"billing_month": "2026-01", "units": 100})
    assert client.get("/api/v1/bills", headers=second).json() == []
