import os

# Default: in-memory SQLite. Set TEST_DATABASE_URL=mysql+pymysql://... to run the suite on MySQL.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ["LLM_PROVIDER"] = "mock"
os.environ["GEMINI_API_KEY"] = ""
os.environ["N8N_WEBHOOK_URL"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402,F401
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def client():
    return TestClient(app)


def register(client, email="alice@example.com", password="Passw0rd123", name="Alice"):
    r = client.post("/api/auth/register", json={"email": email, "password": password, "full_name": name})
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


@pytest.fixture
def auth(client):
    token = register(client)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_bob(client):
    return {"Authorization": f"Bearer {register(client, 'bob@example.com', 'Passw0rd456', 'Bob')}"}


@pytest.fixture
def food_id(client, auth):
    cats = client.get("/api/categories", headers=auth).json()
    return next(c["id"] for c in cats if c["name"] == "Food & Dining")
