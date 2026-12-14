from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import GscDailyMetric, GscSyncJob, SeoPage, SeoQuery


def fetch_metrics(
    session: Session,
    *,
    property_id,
    search_type: str,
    group: str,
    dimension_group: str,
    start: date,
    end: date,
    country: str | None,
    device: str | None,
    q: str | None,
    limit: int,
    offset: int,
) -> dict:
    filters = [
        GscDailyMetric.property_id == property_id,
        GscDailyMetric.dimension_group == dimension_group,
        GscDailyMetric.search_type == search_type,
        GscDailyMetric.metric_date >= start,
        GscDailyMetric.metric_date <= end,
    ]
    if country:
        filters.append(GscDailyMetric.country == country.upper())
    if device:
        filters.append(GscDailyMetric.device == device.upper())

    needs_page = group in {"page", "page_query"}
    needs_query = group in {"query", "page_query"}
    if q and needs_page:
        filters.append(SeoPage.url.contains(q))
    if q and needs_query:
        filters.append(SeoQuery.query_text.contains(q))

    entity = _entity_columns(group)
    fresh = func.max(case((GscDailyMetric.data_state == "fresh", 1), else_=0))
    clicks = func.sum(GscDailyMetric.clicks)
    impressions = func.sum(GscDailyMetric.impressions)
    weighted_position = func.sum(GscDailyMetric.position * GscDailyMetric.impressions)

    grouped = select(*entity, clicks, impressions, weighted_position, fresh).where(*filters)
    if needs_page:
        grouped = grouped.join(SeoPage, SeoPage.id == GscDailyMetric.page_id)
    if needs_query:
        grouped = grouped.join(SeoQuery, SeoQuery.id == GscDailyMetric.query_id)
    grouped = grouped.group_by(*entity)
    total = session.scalar(select(func.count()).select_from(grouped.subquery())) or 0
    if group == "date":
        stmt = grouped.order_by(GscDailyMetric.metric_date.asc())
    else:
        stmt = grouped.order_by(clicks.desc())
    result_rows = session.execute(stmt.limit(limit).offset(offset)).all()

    rows = [_serialize_row(group, row) for row in result_rows]
    totals = _totals(session, filters, needs_page, needs_query)
    fresh_stmt = select(func.count()).select_from(GscDailyMetric).where(*filters, GscDailyMetric.data_state == "fresh")
    if needs_page:
        fresh_stmt = fresh_stmt.join(SeoPage, SeoPage.id == GscDailyMetric.page_id)
    if needs_query:
        fresh_stmt = fresh_stmt.join(SeoQuery, SeoQuery.id == GscDailyMetric.query_id)
    includes_fresh = (session.scalar(fresh_stmt) or 0) > 0
    return {
        "rows": rows,
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "totals": totals,
        "includes_fresh_data": includes_fresh,
    }


def has_successful_sync(session: Session, property_id) -> bool:
    found = (
        session.query(GscSyncJob.id)
        .filter(GscSyncJob.property_id == property_id, GscSyncJob.status == "succeeded")
        .first()
    )
    return found is not None


def default_metric_range(today: date) -> tuple[date, date]:
    end = today - timedelta(days=1)
    start = end - timedelta(days=27)
    return start, end


def _entity_columns(group: str) -> list:
    if group == "date":
        return [GscDailyMetric.metric_date]
    if group == "page":
        return [SeoPage.url]
    if group == "query":
        return [SeoQuery.query_text]
    if group == "country":
        return [GscDailyMetric.country]
    if group == "device":
        return [GscDailyMetric.device]
    if group == "page_query":
        return [SeoPage.url, SeoQuery.query_text]
    raise ValueError("Agrupamento desconhecido.")


def _serialize_row(group: str, row) -> dict:
    clicks = int(row[-4] or 0)
    impressions = int(row[-3] or 0)
    weighted = float(row[-2] or 0)
    fresh = int(row[-1] or 0)
    payload = {
        "date": None,
        "page_url": None,
        "query": None,
        "country": None,
        "device": None,
        "clicks": clicks,
        "impressions": impressions,
        "ctr": (clicks / impressions) if impressions else 0,
        "position": (weighted / impressions) if impressions else 0,
        "data_state": "fresh" if fresh else "final",
    }
    if group == "date":
        payload["date"] = row[0]
    elif group == "page":
        payload["page_url"] = row[0]
    elif group == "query":
        payload["query"] = row[0]
    elif group == "country":
        payload["country"] = row[0]
    elif group == "device":
        payload["device"] = row[0]
    elif group == "page_query":
        payload["page_url"] = row[0]
        payload["query"] = row[1]
    return payload


def _totals(session: Session, filters, needs_page: bool, needs_query: bool) -> dict | None:
    clicks = func.sum(GscDailyMetric.clicks)
    impressions = func.sum(GscDailyMetric.impressions)
    weighted = func.sum(GscDailyMetric.position * GscDailyMetric.impressions)
    stmt = select(func.count(), clicks, impressions, weighted).select_from(GscDailyMetric).where(*filters)
    if needs_page:
        stmt = stmt.join(SeoPage, SeoPage.id == GscDailyMetric.page_id)
    if needs_query:
        stmt = stmt.join(SeoQuery, SeoQuery.id == GscDailyMetric.query_id)
    count, click_sum, impression_sum, weighted_sum = session.execute(stmt).one()
    if not count:
        return None
    click_sum = int(click_sum or 0)
    impression_sum = int(impression_sum or 0)
    weighted_sum = float(weighted_sum or 0)
    return {
        "clicks": click_sum,
        "impressions": impression_sum,
        "ctr": (click_sum / impression_sum) if impression_sum else 0,
        "position": (weighted_sum / impression_sum) if impression_sum else 0,
    }
