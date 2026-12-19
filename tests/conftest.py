import os
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = Path(tempfile.gettempdir()) / f"meterguard_test_{uuid.uuid4().hex}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["JWT_SECRET"] = "test-secret"

ARTIFACT_DIR = BACKEND_DIR / "artifacts"
os.environ.setdefault("MODEL_ARTIFACT_DIR", str(ARTIFACT_DIR))

if not (ARTIFACT_DIR / "metadata.json").exists():
    from ml.train import train

    train(ARTIFACT_DIR, None, None, Path(tempfile.mkdtemp()), 42, False)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def auth(client):
    def _make(email: str | None = None) -> dict:
        email = email or f"user_{uuid.uuid4().hex[:8]}@example.com"
        response = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "secret123",
                "name": "Test User",
                "household_size": 4,
            },
        )
        assert response.status_code == 201, response.text
        token = response.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _make
