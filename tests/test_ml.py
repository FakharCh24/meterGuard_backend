from app.services.features import fill_month_series, next_month


def _add_months(client, headers, start_year: int, start_month: int, count: int, base: float = 250):
    months = []
    for i in range(count):
        ordinal = start_year * 12 + (start_month - 1) + i
        year, mon0 = divmod(ordinal, 12)
        month = f"{year}-{mon0 + 1:02d}"
        units = base + (i % 6) * 12 + (40 if mon0 in (5, 6) else 0)
        resp = client.post(
            "/api/v1/bills", headers=headers, json={"billing_month": month, "units": units}
        )
        assert resp.status_code == 201, resp.text
        months.append(month)
    return months


def test_next_month_prediction_requires_enough_history(client, auth):
    headers = auth()
    _add_months(client, headers, 2026, 1, 3)
    resp = client.get("/api/v1/predictions/next-month", headers=headers)
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert detail["code"] == "insufficient_history"
    assert detail["required"] == 6
    assert detail["available"] == 3


def test_prediction_bill_and_feedback_loop(client, auth):
    headers = auth()
    _add_months(client, headers, 2025, 1, 12)

    resp = client.get("/api/v1/predictions/next-month", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["target_month"] == "2026-01"
    assert body["predicted_units"] > 0
    assert body["estimated_bill"]["estimated_bill"] > 0
    assert body["estimated_bill"]["currency"] == "PKR"
    assert body["model_version"]
    assert body["last_year_same_month"]["month"] == "2025-01"

    # The real bill for the predicted month arrives; confirming it stores the error.
    bill = client.post(
        "/api/v1/bills",
        headers=headers,
        json={"billing_month": "2026-01", "units": 300, "amount_paid": 9000},
    )
    assert bill.status_code == 201
    bill_id = bill.json()["id"]
    actual = client.post(
        f"/api/v1/bills/{bill_id}/actual",
        headers=headers,
        json={"actual_units": 310, "actual_amount": 9200},
    )
    assert actual.status_code == 200, actual.text
    result = actual.json()
    assert result["bill"]["is_confirmed"] is True
    assert result["bill"]["units"] == 310
    assert result["prediction"] is not None
    assert result["prediction"]["actual_units"] == 310
    assert result["prediction"]["prediction_error"] == round(310 - body["predicted_units"], 3)


def test_anomalies_detect_injected_spike(client, auth):
    headers = auth()
    months = _add_months(client, headers, 2024, 1, 14)
    # Add a very high usage month.
    spike = "2025-03"
    spike_units = 1200
    client.post(
        "/api/v1/bills", headers=headers, json={"billing_month": spike, "units": spike_units}
    )

    resp = client.get("/api/v1/anomalies", headers=headers)
    assert resp.status_code == 200, resp.text
    anomalies = resp.json()
    assert isinstance(anomalies, list)
    months_flagged = [a["billing_month"] for a in anomalies]
    assert spike in months_flagged
    flag = next(a for a in anomalies if a["billing_month"] == spike)
    assert flag["status"] == "unexplained"
    assert "3-month average" in flag["explanation"]

    updated = client.patch(
        f"/api/v1/anomalies/{flag['id']}", headers=headers, json={"status": "explained"}
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "explained"

    # Re-running detection keeps the user's status.
    again = client.get("/api/v1/anomalies", headers=headers).json()
    flag_again = next(a for a in again if a["billing_month"] == spike)
    assert flag_again["status"] == "explained"


def test_health_and_model_info(client):
    health = client.get("/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["status"] == "ok"
    assert payload["models"]["consumption_model"]["available"] is True

    info = client.get("/api/v1/model-info")
    assert info.status_code == 200
    body = info.json()
    assert body["consumption_model"]["algorithm"] == "RandomForestRegressor"
    assert body["anomaly_model"]["algorithm"] == "IsolationForest"
    assert "features" in body["consumption_model"]


def test_ml_endpoints_require_auth(client):
    assert client.get("/api/v1/predictions/next-month").status_code == 401
    assert client.get("/api/v1/anomalies").status_code == 401


def test_fill_month_series_interpolates_gaps_and_next_month():
    filled = fill_month_series([("2026-01", 100), ("2026-03", 300)])
    assert filled == [("2026-01", 100.0), ("2026-02", 200.0), ("2026-03", 300.0)]
    assert next_month("2026-12") == "2027-01"
    assert next_month("2026-01") == "2026-02"
