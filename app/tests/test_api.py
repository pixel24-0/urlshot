"""End-to-end API tests for URLShot.

The tests run against a temporary SQLite database that conftest.py wires up
before ``app.main`` is imported, so no test ever touches a real database or
the network.
"""

import sqlite3
from datetime import datetime, timezone

ALIAS = "stats-link-1"


def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_shorten_returns_code_and_short_url(client):
    response = client.post("/api/shorten", json={"url": "https://example.com/docs"})
    assert response.status_code == 201
    body = response.json()
    assert len(body["code"]) == 7
    assert body["short_url"].endswith(body["code"])
    assert body["short_url"].startswith("http")
    assert body["url"] == "https://example.com/docs"
    assert body["expires_at"] is None


def test_redirect_returns_307_and_increments_clicks(client, db):
    created = client.post(
        "/api/shorten", json={"url": "https://example.com/redirect"}
    ).json()
    code = created["code"]

    response = client.get(f"/{code}", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "https://example.com/redirect"
    assert db.get_link(code)["clicks"] == 1


def test_stats_show_click_count(client):
    created = client.post(
        "/api/shorten",
        json={"url": "https://example.com/stats", "custom_alias": ALIAS},
    ).json()
    assert created["code"] == ALIAS

    client.get(f"/{ALIAS}", follow_redirects=False)  # exactly one click

    response = client.get(f"/api/stats/{ALIAS}")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == ALIAS
    assert body["url"] == "https://example.com/stats"
    assert body["clicks"] == 1
    assert body["created_at"]
    assert body["expires_at"] is None


def test_custom_alias_conflict_returns_409(client):
    payload = {"url": "https://example.com/alias", "custom_alias": "my-alias-1"}
    first = client.post("/api/shorten", json=payload)
    assert first.status_code == 201
    assert first.json()["code"] == "my-alias-1"

    second = client.post("/api/shorten", json=payload)
    assert second.status_code == 409
    assert second.json() == {"detail": "alias already taken"}


def test_invalid_url_returns_422(client):
    response = client.post("/api/shorten", json={"url": "notaurl"})
    assert response.status_code == 422
    assert response.json() == {"detail": "url must be a valid http(s) URL"}


def test_alias_with_bad_characters_returns_422(client):
    response = client.post(
        "/api/shorten",
        json={"url": "https://example.com/x", "custom_alias": "bad alias!"},
    )
    assert response.status_code == 422


def test_expires_in_days_sets_future_expiry(client):
    before = datetime.now(timezone.utc)
    response = client.post(
        "/api/shorten",
        json={"url": "https://example.com/expiring", "expires_in_days": 1},
    )
    assert response.status_code == 201
    expires_at = response.json()["expires_at"]
    assert expires_at is not None
    assert datetime.fromisoformat(expires_at) > before


def test_unknown_code_returns_404(client):
    redirect = client.get("/missingcode", follow_redirects=False)
    assert redirect.status_code == 404
    assert redirect.json() == {"detail": "link not found or expired"}

    stats = client.get("/api/stats/missingcode")
    assert stats.status_code == 404


def test_expired_link_returns_404(client, db, test_db_path):
    code = "expiredtest1"
    db.create_link(
        code, "https://example.com/expired", "2020-01-01T00:00:00+00:00", None
    )

    conn = sqlite3.connect(test_db_path)
    try:
        conn.execute(
            "UPDATE links SET expires_at = ? WHERE code = ?",
            ("2020-01-02T00:00:00+00:00", code),
        )
        conn.commit()
    finally:
        conn.close()

    response = client.get(f"/{code}", follow_redirects=False)
    assert response.status_code == 404
    assert response.json() == {"detail": "link not found or expired"}


def test_purge_expired_removes_only_expired_rows(client, db):
    db.create_link(
        "purgetest1",
        "https://example.com/purge",
        "2020-01-01T00:00:00+00:00",
        "2020-01-02T00:00:00+00:00",
    )
    assert db.get_link("purgetest1") is not None

    removed = db.purge_expired()

    assert removed >= 1
    assert db.get_link("purgetest1") is None
    assert db.get_link(ALIAS) is not None  # links without expiry survive
