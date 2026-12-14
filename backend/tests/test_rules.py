from datetime import date, timedelta

from app.services.matching import (
    hostname_matches_property,
    parse_site_list,
    property_type_from_site_url,
    url_matches_prefix,
    url_matches_property,
)
from app.services.windows import (
    DIMENSION_GROUPS,
    backoff_seconds,
    classify_data_state,
    compute_sync_window,
    resolve_dimension_group,
)


def test_property_type_preserves_google_identifiers():
    payload = {
        "siteEntry": [
            {"siteUrl": "sc-domain:example.com", "permissionLevel": "siteOwner"},
            {"siteUrl": "https://www.example.com/blog/", "permissionLevel": "siteFullUser"},
        ]
    }
    sites = parse_site_list(payload)
    assert sites[0].site_url == "sc-domain:example.com"
    assert sites[0].property_type == "domain"
    assert sites[0].permission_level == "siteOwner"
    assert sites[1].site_url == "https://www.example.com/blog/"
    assert sites[1].property_type == "url_prefix"
    assert property_type_from_site_url("https://example.com/") == "url_prefix"


def test_domain_and_prefix_matching():
    assert hostname_matches_property("example.com", "sc-domain:example.com", "domain")
    assert hostname_matches_property("www.example.com", "sc-domain:example.com", "domain")
    assert not hostname_matches_property("example.com.evil", "sc-domain:example.com", "domain")
    assert not hostname_matches_property("notexample.com", "sc-domain:example.com", "domain")
    assert hostname_matches_property("www.example.com", "https://www.example.com/", "url_prefix")
    assert not hostname_matches_property("example.com", "https://www.example.com/", "url_prefix")

    prefix = "https://example.com/blog/"
    assert url_matches_prefix("https://example.com/blog/post", prefix)
    assert url_matches_prefix("https://example.com/blog", prefix)
    assert not url_matches_prefix("https://example.com/blogosphere", prefix)
    assert not url_matches_prefix("https://example.com/other", prefix)
    assert url_matches_property("https://blog.example.com/a", "sc-domain:example.com", "domain")
    assert not url_matches_property("https://example.com.evil/a", "sc-domain:example.com", "domain")


def test_sync_window_backfill_refresh_and_catchup():
    today = date(2026, 10, 15)
    start, end = compute_sync_window(
        today, None, backfill_days=28, refresh_days=5, max_range_days=31, retention_days=480
    )
    assert end == date(2026, 10, 14)
    assert start == date(2026, 9, 17)

    start, end = compute_sync_window(
        today,
        date(2026, 10, 14),
        backfill_days=28,
        refresh_days=5,
        max_range_days=31,
        retention_days=480,
    )
    assert start == date(2026, 10, 10)
    assert end == date(2026, 10, 14)

    start, end = compute_sync_window(
        today,
        date(2026, 8, 1),
        backfill_days=28,
        refresh_days=5,
        max_range_days=31,
        retention_days=480,
    )
    assert start == date(2026, 7, 28)
    assert end == date(2026, 8, 27)
    assert (end - start).days + 1 == 31


def test_fresh_dates_and_backoff_and_groups():
    today = date(2026, 10, 15)
    assert classify_data_state(date(2026, 10, 14), today, 3) == "fresh"
    assert classify_data_state(date(2026, 10, 12), today, 3) == "fresh"
    assert classify_data_state(date(2026, 10, 11), today, 3) == "final"
    assert backoff_seconds(1, 1, 60, None) == 1
    assert backoff_seconds(2, 1, 60, None) == 2
    assert backoff_seconds(3, 1, 60, None) == 4
    assert backoff_seconds(1, 1, 60, "9") == 9
    assert backoff_seconds(8, 1, 10, None) == 10
    assert set(DIMENSION_GROUPS) >= {
        "date",
        "page",
        "query",
        "country",
        "device",
        "page_query",
        "page_country",
        "page_device",
        "query_country",
        "query_device",
    }
    assert resolve_dimension_group("page", "bra", None) == "page_country"
    assert resolve_dimension_group("date", None, "MOBILE") == "device"
