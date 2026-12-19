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
