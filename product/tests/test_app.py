import pytest
from fastapi.testclient import TestClient

from product import app as app_module
from product import db


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Give every test a fresh SQLite file so tests don't leak state across each other."""
    test_db = tmp_path / "test_shortener.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db(test_db)
    return TestClient(app_module.app)


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_shorten_and_redirect(client):
    resp = client.post("/shorten", json={"target_url": "https://example.com/page"})
    assert resp.status_code == 200
    body = resp.json()
    assert "code" in body
    assert body["target_url"] == "https://example.com/page"

    redirect_resp = client.get(f"/{body['code']}", follow_redirects=False)
    assert redirect_resp.status_code == 302
    assert redirect_resp.headers["location"] == "https://example.com/page"


def test_shorten_rejects_bad_url(client):
    resp = client.post("/shorten", json={"target_url": "not-a-url"})
    assert resp.status_code == 422


def test_vanity_code(client):
    resp = client.post("/shorten", json={"target_url": "https://example.com", "vanity_code": "myLink1"})
    assert resp.status_code == 200
    assert resp.json()["code"] == "myLink1"


def test_vanity_code_collision(client):
    client.post("/shorten", json={"target_url": "https://example.com/a", "vanity_code": "dup1"})
    resp = client.post("/shorten", json={"target_url": "https://example.com/b", "vanity_code": "dup1"})
    assert resp.status_code == 409


def test_redirect_unknown_code_404(client):
    resp = client.get("/doesnotexist")
    assert resp.status_code == 404


def test_expired_link_returns_410(client):
    resp = client.post("/shorten", json={"target_url": "https://example.com/x", "ttl_seconds": -1})
    code = resp.json()["code"]
    redirect_resp = client.get(f"/{code}")
    assert redirect_resp.status_code == 410


def test_analytics_tracks_clicks(client):
    resp = client.post("/shorten", json={"target_url": "https://example.com/tracked"})
    code = resp.json()["code"]

    client.get(f"/{code}", follow_redirects=False)
    client.get(f"/{code}", follow_redirects=False)
    client.get(f"/{code}?referrer=twitter", follow_redirects=False)

    analytics_resp = client.get(f"/analytics/{code}")
    assert analytics_resp.status_code == 200
    data = analytics_resp.json()
    assert data["total_clicks"] == 3


def test_analytics_unknown_code_404(client):
    resp = client.get("/analytics/doesnotexist")
    assert resp.status_code == 404
