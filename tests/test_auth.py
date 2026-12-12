def test_register_success_seeds_categories(client):
    r = client.post("/api/auth/register", json={"email": "New@Example.com", "password": "Passw0rd123", "full_name": "New"})
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "new@example.com" and "password" not in str(body["user"])
    cats = client.get("/api/categories", headers={"Authorization": f"Bearer {body['access_token']}"}).json()
    assert len(cats) >= 8


def test_register_duplicate_email_conflict(client, auth):
    r = client.post("/api/auth/register", json={"email": "alice@example.com", "password": "Passw0rd123", "full_name": "A"})
    assert r.status_code == 409


def test_register_weak_password_rejected(client):
    r = client.post("/api/auth/register", json={"email": "x@example.com", "password": "short", "full_name": "X"})
    assert r.status_code == 422 and r.json()["detail"] == "Validation failed"


def test_login_success_and_me(client, auth):
    r = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Passw0rd123"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h).json()["full_name"] == "Alice"


def test_login_invalid_password_and_unknown_user_same_message(client, auth):
    a = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "WrongPass1"})
    b = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "WrongPass1"})
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"]


def test_protected_routes_require_token(client):
    for path in ("/api/expenses", "/api/income", "/api/budgets", "/api/analytics/dashboard", "/api/ai/status"):
        assert client.get(path).status_code == 401
    assert client.get("/api/expenses", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_logout_revokes_token(client, auth):
    assert client.post("/api/auth/logout", headers=auth).status_code == 204
    assert client.get("/api/auth/me", headers=auth).status_code == 401


def test_password_is_hashed_in_db(client, auth):
    from app.database import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).first()
        assert u.password_hash.startswith("$2") and "Passw0rd123" not in u.password_hash


def test_expired_and_tampered_tokens_rejected(client, auth):
    import jwt as pyjwt
    from datetime import datetime, timedelta, timezone
    from app.config import get_settings
    s = get_settings()
    expired = pyjwt.encode({"sub": "1", "jti": "x", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                           s.secret_key, algorithm=s.jwt_algorithm)
    forged = pyjwt.encode({"sub": "1", "jti": "y", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                          "wrong-secret-wrong-secret-wrong-secret", algorithm=s.jwt_algorithm)
    for tok in (expired, forged, auth["Authorization"].split()[1] + "x"):
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_spa_serving_fallback_and_traversal_guard(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.main import mount_frontend
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "index.html").write_text("<html>SPA</html>")
    (tmp_path.parent / "secret.txt").write_text("TOP SECRET")
    a = FastAPI()

    @a.get("/api/ping")
    def ping():
        return {"ok": True}
    assert mount_frontend(a, tmp_path) is True
    c = TestClient(a)
    assert c.get("/api/ping").json() == {"ok": True}
    assert "SPA" in c.get("/expenses").text                      # client-side route falls back to index.html
    assert "console.log" in c.get("/assets/app.js").text
    assert c.get("/api/missing").status_code == 404               # unknown API path is not swallowed by the SPA
    assert "TOP SECRET" not in c.get("/..%2fsecret.txt").text and "TOP SECRET" not in c.get("/../secret.txt").text
    assert mount_frontend(FastAPI(), tmp_path / "nope") is False
