from datetime import datetime, timezone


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


def test_update_and_delete_bill(client, auth):
    headers = auth()
    first = client.post(
        "/api/v1/bills", headers=headers, json={"billing_month": "2026-01", "units": 250, "amount_paid": 6500}
    ).json()
    client.post("/api/v1/bills", headers=headers, json={"billing_month": "2026-02", "units": 280})
    path = f"/api/v1/bills/{first['id']}"

    updated = client.patch(path, headers=headers, json={"billing_month": "2025-12", "units": 240})
    assert updated.status_code == 200, updated.text
    assert updated.json()["billing_month"] == "2025-12"
    assert updated.json()["units"] == 240
    assert updated.json()["amount_paid"] == 6500

    assert client.patch(path, headers=headers, json={"amount_paid": None}).json()["amount_paid"] is None

    clash = client.patch(path, headers=headers, json={"billing_month": "2026-02"})
    assert clash.status_code == 409
    assert clash.json()["detail"]["code"] == "duplicate_month"
    for bad in ({"units": None}, {"billing_month": None}, {"units": -1}, {"billing_month": "2026-13"}):
        assert client.patch(path, headers=headers, json=bad).status_code == 422

    assert client.delete(path, headers=headers).status_code == 204
    assert client.delete(path, headers=headers).status_code == 404
    months = [b["billing_month"] for b in client.get("/api/v1/bills", headers=headers).json()]
    assert months == ["2026-02"]


def test_future_month_is_rejected(client, auth):
    headers = auth()
    now = datetime.now(timezone.utc)
    current = now.strftime("%Y-%m")
    future = f"{now.year + 1}-{now.month:02d}"

    created = client.post("/api/v1/bills", headers=headers, json={"billing_month": current, "units": 100})
    assert created.status_code == 201
    rejected = client.post("/api/v1/bills", headers=headers, json={"billing_month": future, "units": 100})
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "future_month"
    moved = client.patch(
        f"/api/v1/bills/{created.json()['id']}", headers=headers, json={"billing_month": future}
    )
    assert moved.status_code == 422
    assert moved.json()["detail"]["code"] == "future_month"


def test_other_users_cannot_change_a_bill(client, auth):
    owner, other = auth(), auth()
    bill = client.post("/api/v1/bills", headers=owner, json={"billing_month": "2026-01", "units": 100}).json()
    path = f"/api/v1/bills/{bill['id']}"
    assert client.patch(path, headers=other, json={"units": 1}).status_code == 404
    assert client.delete(path, headers=other).status_code == 404
    assert client.patch(path, json={"units": 1}).status_code == 401
    assert client.delete(path).status_code == 401
    assert client.get("/api/v1/bills", headers=owner).json()[0]["units"] == 100


def _feedback(user_id, month):
    from app.core.database import SessionLocal
    from app.modules.predictions.models import Prediction

    with SessionLocal() as db:
        row = db.query(Prediction).filter_by(user_id=user_id, target_month=month).one()
        return row.actual_units, row.actual_bill, row.prediction_error, row.actualized_at is not None


def test_edits_and_deletes_keep_forecast_feedback_in_step(client, auth):
    headers = auth()
    user_id = client.get("/api/v1/auth/me", headers=headers).json()["id"]
    for month in range(1, 7):
        client.post("/api/v1/bills", headers=headers, json={"billing_month": f"2025-{month:02d}", "units": 250})
    predicted = client.get("/api/v1/predictions/next-month", headers=headers).json()["predicted_units"]

    bill = client.post(
        "/api/v1/bills", headers=headers, json={"billing_month": "2025-07", "units": 300, "amount_paid": 9000}
    ).json()
    path = f"/api/v1/bills/{bill['id']}"
    # Confirming without an amount keeps the amount already on the bill.
    client.post(f"{path}/actual", headers=headers, json={"actual_units": 310})
    assert _feedback(user_id, "2025-07") == (310, 9000, round(310 - predicted, 3), True)

    client.patch(path, headers=headers, json={"units": 320, "amount_paid": 9500})
    assert _feedback(user_id, "2025-07") == (320, 9500, round(320 - predicted, 3), True)

    client.patch(path, headers=headers, json={"billing_month": "2025-08"})
    assert _feedback(user_id, "2025-07") == (None, None, None, False)

    client.patch(path, headers=headers, json={"billing_month": "2025-07"})
    assert _feedback(user_id, "2025-07")[0] == 320
    assert client.delete(path, headers=headers).status_code == 204
    assert _feedback(user_id, "2025-07") == (None, None, None, False)


def test_calculate_bill_for_any_units(client, auth):
    headers = auth()
    result = client.get("/api/v1/bills/calculate", headers=headers, params={"units": 150})
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["units"] == 150
    assert body["energy_charge"] == 3950
    assert body["estimated_bill"] == 4150
    assert [slab["units"] for slab in body["breakdown"]] == [100, 50]
    assert client.get("/api/v1/bills", headers=headers).json() == []

    for bad in ({}, {"units": -1}, {"units": "abc"}, {"units": "nan"}, {"units": "inf"}):
        assert client.get("/api/v1/bills/calculate", headers=headers, params=bad).status_code == 422
    assert client.get("/api/v1/bills/calculate", params={"units": 1}).status_code == 401


def test_very_old_month_is_rejected(client, auth):
    headers = auth()
    for month in ("0001-01", "1900-01", "1999-12"):
        resp = client.post("/api/v1/bills", headers=headers, json={"billing_month": month, "units": 100})
        assert resp.status_code == 422
        assert resp.json()["detail"]["code"] == "month_too_old"
    oldest = client.post("/api/v1/bills", headers=headers, json={"billing_month": "2000-01", "units": 100})
    assert oldest.status_code == 201
    moved = client.patch(
        f"/api/v1/bills/{oldest.json()['id']}", headers=headers, json={"billing_month": "1999-12"}
    )
    assert moved.json()["detail"]["code"] == "month_too_old"


def test_ids_too_large_to_exist_are_not_found(client, auth):
    headers = auth()
    meter = client.post("/api/v1/meters", headers=headers, json={"name": "Home"}).json()
    for huge in (2**31, 10**20):
        for method, path, body in (
            ("PATCH", f"/bills/{huge}", {"units": 1}),
            ("DELETE", f"/bills/{huge}", None),
            ("POST", f"/bills/{huge}/actual", {"actual_units": 1}),
            ("GET", f"/meters/{huge}", None),
            ("DELETE", f"/meters/{meter['id']}/readings/{huge}", None),
            ("PATCH", f"/anomalies/{huge}", {"status": "explained"}),
        ):
            resp = client.request(method, f"/api/v1{path}", headers=headers, json=body)
            assert resp.status_code == 404, path
