from datetime import date, timedelta

from app.config import get_settings
from app.models import Domain, GoogleConnection, Project, SeoPage, User
from app.security import hash_password
from app.services.crypto import load_cipher
from app.services.gsc_client import GscApiError
from app.services.keys import page_key_for
from app.services.matching import SiteEntry
from app.services.properties import import_sites, unlink_domain
from app.clock import utcnow
from app.models import GscDailyMetric
from app.services.gsc_sync import run_sync
from app.models import GscSyncJob, SearchConsoleProperty


class FakeGsc:
    def __init__(self, slices: dict[tuple[str, ...], list[dict]]) -> None:
        self.slices = slices
        self.calls: list[dict] = []

    def query_page(self, site_url: str, body: dict) -> dict:
        self.calls.append(body)
        rows = self.slices.get(tuple(body["dimensions"]), [])
        start = body["startRow"]
        limit = body["rowLimit"]
        return {"rows": rows[start : start + limit]}

    def close(self) -> None:
        return None


def _settings(**overrides):
    base = {
        "gsc_dimension_groups": "date,page,query,country,device",
        "gsc_row_limit": 25000,
        "gsc_max_rows_per_group": 100000,
        "gsc_fresh_days": 3,
        "gsc_search_type": "web",
    }
    base.update(overrides)
    return get_settings().model_copy(update=base)


def _world(session):
    cipher = load_cipher(get_settings())
    user = User(email="ana@example.com", password_hash=hash_password("senha-forte"))
    project = Project(owner=user, name="Cliente")
    root = Domain(project=project, hostname="example.com")
    www = Domain(project=project, hostname="www.example.com")
    connection = GoogleConnection(
        user=user,
        scopes="https://www.googleapis.com/auth/webmasters.readonly",
        access_token_encrypted=cipher.encrypt("ya29.SECRET-ACCESS-TOKEN"),
        refresh_token_encrypted=cipher.encrypt("1//SECRET-REFRESH"),
        token_expires_at=utcnow() + timedelta(hours=1),
        status="active",
    )
    session.add_all([user, project, root, www, connection])
    session.commit()
    manual = SeoPage(
        project_id=project.id,
        domain_id=www.id,
        url="https://www.example.com/guia",
        page_key=page_key_for(project.id, None, "https://www.example.com/guia"),
        source="manual",
    )
    session.add(manual)
    session.commit()
    sites = [
        SiteEntry("sc-domain:example.com", "siteOwner", "domain"),
        SiteEntry("https://www.example.com/blog/", "siteRestrictedUser", "url_prefix"),
    ]
    props = import_sites(session, connection, sites)
    session.refresh(manual)
    return user, project, root, www, connection, props, manual


def test_import_links_exact_properties_and_respects_unlink(session):
    _user, _project, root, www, connection, props, manual = _world(session)
    by_url = {item.site_url: item for item in props}
    assert set(by_url) == {"sc-domain:example.com", "https://www.example.com/blog/"}
    assert by_url["sc-domain:example.com"].property_type == "domain"
    assert by_url["https://www.example.com/blog/"].property_type == "url_prefix"
    assert by_url["https://www.example.com/blog/"].permission_level == "siteRestrictedUser"

    domain_prop = by_url["sc-domain:example.com"]
    linked = {link.domain.hostname for link in domain_prop.domain_links}
    assert linked == {"example.com", "www.example.com"}
    prefix_linked = {link.domain.hostname for link in by_url["https://www.example.com/blog/"].domain_links}
    assert prefix_linked == {"www.example.com"}
    assert manual.property_id == by_url["https://www.example.com/blog/"].id or manual.property_id == domain_prop.id

    unlink_domain(session, domain_prop, root)
    import_sites(session, connection, [SiteEntry("sc-domain:example.com", "siteOwner", "domain")])
    session.refresh(domain_prop)
    assert root.hostname not in {link.domain.hostname for link in domain_prop.domain_links}


def test_sync_is_incremental_idempotent_and_marks_fresh_data(session):
    _user, _project, _root, _www, _connection, props, manual = _world(session)
    prop = next(item for item in props if item.site_url == "sc-domain:example.com")
    today = date(2026, 10, 15)
    slices = {
        ("date",): [
            {"keys": ["2026-10-11"], "clicks": 10, "impressions": 100, "ctr": 0.1, "position": 8},
            {"keys": ["2026-10-14"], "clicks": 4, "impressions": 80, "ctr": 0.05, "position": 6},
            {"keys": ["2026-10-14"], "clicks": 4, "impressions": 80, "ctr": 0.05, "position": 6},
        ],
        ("date", "page"): [
            {
                "keys": ["2026-10-14", "https://www.example.com/guia"],
                "clicks": 3,
                "impressions": 30,
                "ctr": 0.1,
                "position": 4,
            },
            {
                "keys": ["2026-10-14", "https://example.com/raiz"],
                "clicks": 1,
                "impressions": 50,
                "ctr": 0.02,
                "position": 12,
            },
        ],
        ("date", "query"): [
            {"keys": ["2026-10-14", "guia de seo"], "clicks": 2, "impressions": 20, "ctr": 0.1, "position": 5}
        ],
        ("date", "country"): [
            {"keys": ["2026-10-14", "bra"], "clicks": 4, "impressions": 80, "ctr": 0.05, "position": 6}
        ],
        ("date", "device"): [
            {"keys": ["2026-10-14", "MOBILE"], "clicks": 4, "impressions": 80, "ctr": 0.05, "position": 6}
        ],
    }
    job = GscSyncJob(
        property_id=prop.id,
        trigger="manual",
        status="pending",
        range_start=date(2026, 10, 11),
        range_end=date(2026, 10, 14),
    )
    session.add(job)
    session.commit()
    run_sync(session, job, FakeGsc(slices), _settings(), today=today)
    session.refresh(job)
    assert job.status == "succeeded"
    assert job.requests_made == 5

    date_rows = (
        session.query(GscDailyMetric)
        .filter(GscDailyMetric.property_id == prop.id, GscDailyMetric.dimension_group == "date")
        .order_by(GscDailyMetric.metric_date)
        .all()
    )
    assert len(date_rows) == 2
    assert date_rows[0].data_state == "final"
    assert date_rows[1].data_state == "fresh"
    assert date_rows[1].clicks == 4

    session.refresh(manual)
    assert manual.source == "manual"
    created = session.query(SeoPage).filter(SeoPage.url == "https://example.com/raiz").one()
    assert created.domain.hostname == "example.com"
    assert created.source == "search_console"

    slices[("date",)][1]["clicks"] = 9
    slices[("date",)].pop()
    run_sync(session, job, FakeGsc(slices), _settings(), today=today)
    session.expire_all()
    updated = (
        session.query(GscDailyMetric)
        .filter(
            GscDailyMetric.property_id == prop.id,
            GscDailyMetric.dimension_group == "date",
            GscDailyMetric.metric_date == date(2026, 10, 14),
        )
        .all()
    )
    assert len(updated) == 1
    assert updated[0].clicks == 9
    assert session.query(SeoPage).filter(SeoPage.url == "https://www.example.com/guia").count() == 1


def test_quota_failure_is_recorded_on_the_job(session):
    _user, _project, _root, _www, _connection, props, _manual = _world(session)
    prop = props[0]

    class Boom:
        def query_page(self, _site_url, _body):
            raise GscApiError("quota", 429)

    job = GscSyncJob(
        property_id=prop.id,
        trigger="manual",
        status="pending",
        range_start=date(2026, 10, 1),
        range_end=date(2026, 10, 14),
    )
    session.add(job)
    session.commit()
    run_sync(session, job, Boom(), _settings(gsc_dimension_groups="date"), today=date(2026, 10, 15))
    session.refresh(job)
    assert job.status == "failed"
    assert "cota" in (job.error_message or "")


def test_expected_tables_and_unique_constraints():
    from app.database import Base

    names = set(Base.metadata.tables)
    assert {
        "google_connections",
        "search_console_properties",
        "seo_pages",
        "seo_queries",
        "gsc_daily_metrics",
        "gsc_sync_jobs",
    } <= names
    metrics = Base.metadata.tables["gsc_daily_metrics"]
    assert any(constraint.name == "uq_gsc_daily_metrics_dedupe" for constraint in metrics.constraints)
    domains = Base.metadata.tables["domains"]
    assert any(constraint.name == "uq_domains_project_hostname" for constraint in domains.constraints)
    properties = Base.metadata.tables["search_console_properties"]
    assert any(constraint.name == "uq_gsc_property_site" for constraint in properties.constraints)
    assert "ix_gsc_metrics_property_group_date" in {index.name for index in metrics.indexes}
