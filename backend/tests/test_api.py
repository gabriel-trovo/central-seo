import uuid
from datetime import timedelta

from app.clock import utcnow
from app.database import SessionLocal
from app.models import GoogleConnection, GoogleOAuthState, GscSyncJob
from app.services.crypto import load_cipher
from app.services.matching import SiteEntry
from app.config import get_settings


def _auth(client, email="ana@example.com"):
    response = client.post("/api/auth/register", json={"email": email, "password": "senha-forte"})
    assert response.status_code == 201, response.text
    payload = response.json()
    return {"Authorization": f"Bearer {payload['access_token']}"}, payload["user"]["id"]


def test_register_project_and_disconnected_overview(client):
    headers, _user_id = _auth(client)
    created = client.post("/api/projects", json={"name": "Sites"}, headers=headers)
    assert created.status_code == 201
    project_id = created.json()["id"]
    overview = client.get(f"/api/projects/{project_id}/overview", headers=headers)
    body = overview.json()
    assert body["domains"] == 0
    assert body["urls"] == 0
    assert body["gsc_connected"] is False
    assert "clicks" not in body
    assert "impressions" not in body

    imported = client.post(
        f"/api/projects/{project_id}/urls/import",
        json={"urls": ["https://www.Example.com/guia", "não-é-url", "https://www.example.com/guia"]},
        headers=headers,
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["created_domains"] == 1
    assert imported.json()["created_pages"] == 1
    assert imported.json()["existing_pages"] == 0
    assert len(imported.json()["rejected"]) == 1

    domains = client.get(f"/api/projects/{project_id}/domains", headers=headers).json()
    assert domains[0]["hostname"] == "www.example.com"
    assert domains[0]["url_count"] == 1


def test_oauth_callback_imports_properties_and_hides_tokens(client, monkeypatch):
    headers, user_id = _auth(client)
    project_id = client.post("/api/projects", json={"name": "Sites"}, headers=headers).json()["id"]
    client.post(f"/api/projects/{project_id}/domains", json={"hostname": "example.com"}, headers=headers)

    authorize = client.get("/api/integrations/google/authorize", headers=headers)
    assert authorize.status_code == 200
    assert "webmasters.readonly" in authorize.json()["authorization_url"]
    assert "access_type=offline" in authorize.json()["authorization_url"]

    session = SessionLocal()
    state = session.query(GoogleOAuthState).one().state
    session.close()

    def fake_exchange(_code, _settings, http=None):
        from app.services.gsc_client import OAuthTokens

        return OAuthTokens(
            access_token="ya29.SECRET-ACCESS-TOKEN",
            refresh_token="1//SECRET-REFRESH",
            expires_at=utcnow() + timedelta(hours=1),
            scopes="https://www.googleapis.com/auth/webmasters.readonly",
        )

    class FakeClient:
        def list_sites(self):
            return [
                SiteEntry("sc-domain:example.com", "siteOwner", "domain"),
                SiteEntry("https://www.example.com/blog/", "siteFullUser", "url_prefix"),
            ]

        def close(self):
            return None

    monkeypatch.setattr("app.api.integrations.exchange_authorization_code", fake_exchange)
    monkeypatch.setattr("app.api.integrations.build_client", lambda *args, **kwargs: FakeClient())

    response = client.get(
        "/api/integrations/google/callback",
        params={"code": "abc", "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "conectado=1" in response.headers["location"]

    status = client.get("/api/integrations/google/status", headers=headers).json()
    assert status["gsc_connected"] is True
    assert "ya29.SECRET-ACCESS-TOKEN" not in str(status)
    assert "1//SECRET-REFRESH" not in str(status)
    assert "access_token" not in status["connections"][0]

    properties = client.get("/api/search-console/properties", headers=headers).json()
    by_url = {item["site_url"]: item for item in properties}
    assert by_url["sc-domain:example.com"]["property_type"] == "domain"
    assert by_url["https://www.example.com/blog/"]["property_type"] == "url_prefix"
    assert "example.com" in {item["hostname"] for item in by_url["sc-domain:example.com"]["linked_domains"]}

    session = SessionLocal()
    stored = session.query(GoogleConnection).filter(GoogleConnection.user_id == uuid.UUID(user_id)).one()
    cipher = load_cipher(get_settings())
    assert cipher.decrypt(stored.access_token_encrypted) == "ya29.SECRET-ACCESS-TOKEN"
    assert stored.access_token_encrypted != "ya29.SECRET-ACCESS-TOKEN"
    prop = next(item for item in stored.properties if item.site_url == "sc-domain:example.com")
    prop_id = prop.id
    session.close()

    class SyncClient:
        def query_page(self, _site_url, body):
            if body["dimensions"] == ["date"]:
                start = body["startRow"]
                rows = [
                    {"keys": ["2026-10-10"], "clicks": 2, "impressions": 20, "ctr": 0.1, "position": 9},
                    {"keys": ["2026-10-11"], "clicks": 3, "impressions": 30, "ctr": 0.1, "position": 8},
                ]
                return {"rows": rows[start : start + body["rowLimit"]]}
            return {"rows": []}

        def close(self):
            return None

    monkeypatch.setattr("app.services.dispatcher.build_client", lambda *args, **kwargs: SyncClient())
    end = utcnow().date() - timedelta(days=1)
    start = end - timedelta(days=1)

    class SyncClientDated(SyncClient):
        def query_page(self, site_url, body):
            if body["dimensions"] == ["date"]:
                rows = [
                    {"keys": [start.isoformat()], "clicks": 2, "impressions": 20, "ctr": 0.1, "position": 9},
                    {"keys": [end.isoformat()], "clicks": 3, "impressions": 30, "ctr": 0.1, "position": 8},
                ]
                offset = body["startRow"]
                return {"rows": rows[offset : offset + body["rowLimit"]]}
            return {"rows": []}

    monkeypatch.setattr("app.services.dispatcher.build_client", lambda *args, **kwargs: SyncClientDated())
    synced = client.post(
        f"/api/search-console/properties/{prop_id}/sync",
        json={"start_date": start.isoformat(), "end_date": end.isoformat()},
        headers=headers,
    )
    assert synced.status_code == 202, synced.text
    assert synced.json()["status"] == "succeeded"
    assert "ya29" not in synced.text

    metrics = client.get(
        f"/api/search-console/properties/{prop_id}/metrics",
        params={"group": "date", "start_date": start.isoformat(), "end_date": end.isoformat()},
        headers=headers,
    )
    body = metrics.json()
    assert body["position_kind"] == "search_console_average"
    assert body["totals"]["clicks"] == 5
    assert body["totals"]["impressions"] == 50
    assert len(body["rows"]) == 2
    assert body["property_type"] == "domain"

    again = client.post(
        f"/api/search-console/properties/{prop_id}/sync",
        json={"start_date": start.isoformat(), "end_date": end.isoformat()},
        headers=headers,
    )
    assert again.status_code == 202
    session = SessionLocal()
    count = session.query(GscSyncJob).count()
    from app.models import GscDailyMetric

    metric_count = session.query(GscDailyMetric).filter(GscDailyMetric.dimension_group == "date").count()
    session.close()
    assert count == 2
    assert metric_count == 2


def test_second_sync_is_rejected_while_one_is_pending(client):
    headers, _user_id = _auth(client, "outra@example.com")
    session = SessionLocal()
    from app.models import User

    user = session.query(User).filter(User.email == "outra@example.com").one()
    cipher = load_cipher(get_settings())
    connection = GoogleConnection(
        user_id=user.id,
        scopes="https://www.googleapis.com/auth/webmasters.readonly",
        access_token_encrypted=cipher.encrypt("access"),
        refresh_token_encrypted=cipher.encrypt("refresh"),
        token_expires_at=utcnow() + timedelta(hours=1),
        status="active",
    )
    session.add(connection)
    session.flush()
    from app.models import SearchConsoleProperty

    prop = SearchConsoleProperty(
        connection_id=connection.id,
        site_url="sc-domain:example.com",
        property_type="domain",
        permission_level="siteOwner",
        is_listed=True,
    )
    session.add(prop)
    session.flush()
    session.add(
        GscSyncJob(
            property_id=prop.id,
            trigger="manual",
            status="pending",
            range_start=utcnow().date(),
            range_end=utcnow().date(),
        )
    )
    session.commit()
    prop_id = prop.id
    session.close()

    response = client.post(f"/api/search-console/properties/{prop_id}/sync", json={}, headers=headers)
    assert response.status_code == 409
