def _create_meter(client, headers, **overrides):
    body = {"name": "Main house", "meter_number": "LESCO-123", "safe_limit": 200}
    body.update(overrides)
    response = client.post("/api/v1/meters", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_meter_crud(client, auth):
    headers = auth()
    meter = _create_meter(client, headers)
    assert meter["name"] == "Main house"
    assert meter["safe_limit"] == 200
    assert meter["billing_cycle_start_day"] == 1

    listing = client.get("/api/v1/meters", headers=headers)
    assert [m["id"] for m in listing.json()] == [meter["id"]]

    updated = client.patch(
        f"/api/v1/meters/{meter['id']}",
        headers=headers,
        json={"name": "Upstairs", "billing_cycle_start_day": 15},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Upstairs"
    assert updated.json()["billing_cycle_start_day"] == 15
    assert updated.json()["meter_number"] == "LESCO-123"

    fetched = client.get(f"/api/v1/meters/{meter['id']}", headers=headers)
    assert fetched.json()["name"] == "Upstairs"

    deleted = client.delete(f"/api/v1/meters/{meter['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/meters/{meter['id']}", headers=headers).status_code == 404


def test_meter_validation_and_duplicates(client, auth):
    headers = auth()
    _create_meter(client, headers)
    dup = client.post(
        "/api/v1/meters", headers=headers, json={"name": "Other", "meter_number": "lesco-123"}
    )
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "duplicate_meter_number"

    for bad in (
        {"name": "  "},
        {"name": "X", "safe_limit": 0},
        {"name": "X", "billing_cycle_start_day": 32},
    ):
        assert client.post("/api/v1/meters", headers=headers, json=bad).status_code == 422

    # Meters without a number never clash with each other.
    _create_meter(client, headers, name="Shop", meter_number=None)
    _create_meter(client, headers, name="Shed", meter_number=None)


def test_readings_flow_and_ordering(client, auth):
    headers = auth()
    meter = _create_meter(client, headers)
    base = f"/api/v1/meters/{meter['id']}/readings"

    first = client.post(base, headers=headers, json={"reading": 1000, "recorded_at": "2026-11-01T09:00:00Z"})
    assert first.status_code == 201, first.text
    third = client.post(base, headers=headers, json={"reading": 1200, "recorded_at": "2026-11-20T09:00:00Z"})
    assert third.status_code == 201
    middle = client.post(base, headers=headers, json={"reading": 1100, "recorded_at": "2026-11-10T09:00:00Z"})
    assert middle.status_code == 201

    values = [r["reading"] for r in client.get(base, headers=headers).json()]
    assert values == [1000, 1100, 1200]

    lower = client.post(base, headers=headers, json={"reading": 1150, "recorded_at": "2026-11-25T09:00:00Z"})
    assert lower.status_code == 422
    assert lower.json()["detail"]["code"] == "reading_decreased"

    too_high = client.post(base, headers=headers, json={"reading": 1300, "recorded_at": "2026-11-15T09:00:00Z"})
    assert too_high.status_code == 422
    assert too_high.json()["detail"]["code"] == "reading_exceeds_later"

    future = client.post(base, headers=headers, json={"reading": 5000, "recorded_at": "2099-01-01T00:00:00Z"})
    assert future.status_code == 422
    assert future.json()["detail"]["code"] == "reading_in_future"

    negative = client.post(base, headers=headers, json={"reading": -1, "recorded_at": "2026-11-26T09:00:00Z"})
    assert negative.status_code == 422

    reading_id = middle.json()["id"]
    assert client.delete(f"{base}/{reading_id}", headers=headers).status_code == 204
    assert client.delete(f"{base}/{reading_id}", headers=headers).status_code == 404
    assert [r["reading"] for r in client.get(base, headers=headers).json()] == [1000, 1200]


def test_deleting_meter_removes_its_readings(client, auth):
    headers = auth()
    meter = _create_meter(client, headers)
    base = f"/api/v1/meters/{meter['id']}/readings"
    client.post(base, headers=headers, json={"reading": 10, "recorded_at": "2026-10-01T00:00:00Z"})
    assert client.delete(f"/api/v1/meters/{meter['id']}", headers=headers).status_code == 204
    assert client.get(base, headers=headers).status_code == 404


def test_meters_are_isolated_between_users(client, auth):
    owner = auth()
    other = auth()
    meter = _create_meter(client, owner)
    path = f"/api/v1/meters/{meter['id']}"

    assert client.get("/api/v1/meters", headers=other).json() == []
    assert client.get(path, headers=other).status_code == 404
    assert client.patch(path, headers=other, json={"name": "Hijack"}).status_code == 404
    assert client.delete(path, headers=other).status_code == 404
    assert client.get(f"{path}/readings", headers=other).status_code == 404
    assert client.post(
        f"{path}/readings", headers=other, json={"reading": 1, "recorded_at": "2026-10-01T00:00:00Z"}
    ).status_code == 404
    # The owner's meter is untouched.
    assert client.get(path, headers=owner).json()["name"] == "Main house"


def test_meter_routes_require_auth(client):
    assert client.get("/api/v1/meters").status_code == 401
    assert client.post("/api/v1/meters", json={"name": "X"}).status_code == 401


def test_update_reading(client, auth):
    headers = auth()
    meter = _create_meter(client, headers)
    base = f"/api/v1/meters/{meter['id']}/readings"
    ids = [
        client.post(
            base, headers=headers, json={"reading": value, "recorded_at": f"2026-11-{day}T09:00:00Z"}
        ).json()["id"]
        for value, day in ((1000, "01"), (1100, "10"), (1200, "20"))
    ]
    middle = f"{base}/{ids[1]}"

    updated = client.patch(middle, headers=headers, json={"reading": 1150})
    assert updated.status_code == 200, updated.text
    assert updated.json()["reading"] == 1150
    assert updated.json()["recorded_at"].startswith("2026-11-10T09:00:00")
    # A reading is never compared with its own old value.
    assert client.patch(middle, headers=headers, json={"reading": 1050}).status_code == 200

    for body, code in (
        ({"reading": 900}, "reading_decreased"),
        ({"reading": 1300}, "reading_exceeds_later"),
        ({"recorded_at": "2026-11-25T09:00:00Z"}, "reading_decreased"),
        ({"recorded_at": "2099-01-01T00:00:00Z"}, "reading_in_future"),
    ):
        rejected = client.patch(middle, headers=headers, json=body)
        assert rejected.status_code == 422
        assert rejected.json()["detail"]["code"] == code
    assert client.patch(middle, headers=headers, json={"reading": None}).status_code == 422
    assert [r["reading"] for r in client.get(base, headers=headers).json()] == [1000, 1050, 1200]

    assert client.patch(f"{base}/999999", headers=headers, json={"reading": 1}).status_code == 404
    assert client.patch(middle, headers=auth(), json={"reading": 1}).status_code == 404
