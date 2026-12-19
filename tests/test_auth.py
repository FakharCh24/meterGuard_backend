def test_register_login_and_me(client):
    email = "auth_user@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret123", "name": "Ayesha", "household_size": 5},
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == email
    assert body["user"]["household_size"] == 5

    dup = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret123", "name": "Ayesha"},
    )
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "email_taken"

    bad = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-pass"})
    assert bad.status_code == 401

    login = client.post("/api/v1/auth/login", json={"email": email, "password": "secret123"})
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["name"] == "Ayesha"


def test_me_requires_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_register_validation(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "123", "name": ""},
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_error"


def test_register_rejects_blank_name_bad_email_and_blank_password(client):
    good = {"email": "signup_checks@example.com", "password": "secret123", "name": "  Ayesha  "}
    for bad in (
        {"name": "   "},
        {"email": "a b@example.com"},
        {"email": "a@b@example.com"},
        {"email": "@example.com"},
        {"password": "      "},
    ):
        resp = client.post("/api/v1/auth/register", json=good | bad)
        assert resp.status_code == 422, bad
        assert resp.json()["code"] == "validation_error"
    created = client.post("/api/v1/auth/register", json=good)
    assert created.status_code == 201
    assert created.json()["user"]["name"] == "Ayesha"


def _account(client, email):
    body = {"email": email, "password": "secret123", "name": "Ayesha", "household_size": 4}
    return {"Authorization": f"Bearer {client.post('/api/v1/auth/register', json=body).json()['access_token']}"}


def _login(client, email, password):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_update_profile(client):
    headers = _account(client, "profile@example.com")
    updated = client.patch("/api/v1/auth/me", headers=headers, json={"household_size": 7})
    assert updated.status_code == 200
    assert updated.json()["household_size"] == 7
    assert updated.json()["name"] == "Ayesha"
    assert client.patch("/api/v1/auth/me", headers=headers, json={"name": " Sana "}).json()["name"] == "Sana"
    for bad in ({"name": " "}, {"name": None}, {"household_size": 0}, {"household_size": None}):
        assert client.patch("/api/v1/auth/me", headers=headers, json=bad).status_code == 422
    assert client.get("/api/v1/auth/me", headers=headers).json()["household_size"] == 7
    assert client.patch("/api/v1/auth/me", json={"name": "X"}).status_code == 401


def test_change_password_replaces_old_tokens(client):
    email = "change_password@example.com"
    old = _account(client, email)
    path = "/api/v1/auth/change-password"

    wrong = client.post(path, headers=old, json={"current_password": "nope", "new_password": "newsecret"})
    assert wrong.status_code == 403
    assert wrong.json()["detail"]["code"] == "wrong_password"
    for bad in ("123", "       "):
        body = {"current_password": "secret123", "new_password": bad}
        assert client.post(path, headers=old, json=body).status_code == 422

    changed = client.post(path, headers=old, json={"current_password": "secret123", "new_password": "newsecret"})
    assert changed.status_code == 200
    new = {"Authorization": f"Bearer {changed.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=new).status_code == 200
    rejected = client.get("/api/v1/auth/me", headers=old)
    assert rejected.status_code == 401
    assert rejected.json()["detail"]["code"] == "invalid_token"
    assert _login(client, email, "secret123").status_code == 401
    assert _login(client, email, "newsecret").status_code == 200


def test_delete_account_removes_its_data_only(client):
    from app.core.database import SessionLocal
    from app.modules.bills.models import Bill
    from app.modules.meters.models import Meter, Reading
    from app.modules.ml.models import AnomalyFlag
    from app.modules.predictions.models import Prediction

    def row_counts():
        with SessionLocal() as db:
            return [db.query(m).count() for m in (Bill, Prediction, AnomalyFlag, Meter, Reading)]

    other = _account(client, "delete_other@example.com")
    client.post("/api/v1/bills", headers=other, json={"billing_month": "2025-01", "units": 100})
    before = row_counts()

    email = "delete_me@example.com"
    headers = _account(client, email)
    for month in range(1, 10):
        units = 1500 if month == 9 else 250
        client.post("/api/v1/bills", headers=headers, json={"billing_month": f"2025-{month:02d}", "units": units})
    client.get("/api/v1/predictions/next-month", headers=headers)
    client.get("/api/v1/anomalies", headers=headers)
    meter = client.post("/api/v1/meters", headers=headers, json={"name": "Home"}).json()
    client.post(
        f"/api/v1/meters/{meter['id']}/readings",
        headers=headers,
        json={"reading": 10, "recorded_at": "2026-10-01T00:00:00Z"},
    )
    assert all(now > old for now, old in zip(row_counts(), before))

    wrong = client.request("DELETE", "/api/v1/auth/me", headers=headers, json={"password": "nope"})
    assert wrong.status_code == 403
    assert client.request("DELETE", "/api/v1/auth/me", headers=headers).status_code == 422
    gone = client.request("DELETE", "/api/v1/auth/me", headers=headers, json={"password": "secret123"})
    assert gone.status_code == 204
    assert row_counts() == before
    assert len(client.get("/api/v1/bills", headers=other).json()) == 1

    # SQLite may give the freed id to the next account; the old token must not open it.
    _account(client, "delete_next@example.com")
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert _login(client, email, "secret123").status_code == 401


def test_login_is_limited_after_repeated_wrong_passwords(client, monkeypatch):
    from app.modules.auth import login_limit

    now = [1000.0]
    monkeypatch.setattr(login_limit.time, "monotonic", lambda: now[0])
    email, other = "limited@example.com", "not_limited@example.com"
    _account(client, email)
    _account(client, other)

    # A correct password in between starts the count again.
    for _ in range(login_limit.MAX_FAILURES - 1):
        assert _login(client, email, "wrong").status_code == 401
    assert _login(client, email, "secret123").status_code == 200

    for _ in range(login_limit.MAX_FAILURES):
        assert _login(client, email, "wrong").status_code == 401
    blocked = _login(client, email, "secret123")
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "too_many_attempts"
    assert int(blocked.headers["Retry-After"]) > 0
    assert _login(client, other, "secret123").status_code == 200

    now[0] += login_limit.WINDOW_SECONDS + 1
    assert _login(client, email, "secret123").status_code == 200
