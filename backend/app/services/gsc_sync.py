import logging
from datetime import date

from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import Settings
from app.models import GscDailyMetric, GscSyncJob, SearchConsoleProperty
from app.services.catalog import get_or_create_page, get_or_create_query
from app.services.gsc_client import GscApiError
from app.services.keys import metric_dedupe_key, parse_metric_keys
from app.services.windows import DIMENSION_GROUPS, classify_data_state

logger = logging.getLogger(__name__)


def collect_rows(client, site_url: str, body: dict, row_limit: int, max_rows: int) -> tuple[list[dict], int, bool]:
    rows: list[dict] = []
    requests_made = 0
    start_row = 0
    truncated = False
    while True:
        page_body = {**body, "rowLimit": row_limit, "startRow": start_row}
        payload = client.query_page(site_url, page_body)
        requests_made += 1
        batch = payload.get("rows") or []
        rows.extend(batch)
        if len(batch) < row_limit:
            break
        start_row += row_limit
        if start_row >= max_rows:
            truncated = True
            break
    return rows, requests_made, truncated


def _write_group(
    session: Session,
    prop: SearchConsoleProperty,
    *,
    group: str,
    rows: list[dict],
    search_type: str,
    start: date,
    end: date,
    today: date,
    fresh_days: int,
    user_id,
) -> tuple[int, int]:
    dimensions = DIMENSION_GROUPS[group]
    session.query(GscDailyMetric).filter(
        GscDailyMetric.property_id == prop.id,
        GscDailyMetric.dimension_group == group,
        GscDailyMetric.search_type == search_type,
        GscDailyMetric.metric_date >= start,
        GscDailyMetric.metric_date <= end,
    ).delete(synchronize_session=False)

    prepared: dict[str, GscDailyMetric] = {}
    skipped = 0
    for row in rows:
        keys = row.get("keys") or []
        try:
            parsed = parse_metric_keys(dimensions, keys)
            metric_date = date.fromisoformat(parsed["date"])
        except (ValueError, KeyError):
            skipped += 1
            continue
        if metric_date < start or metric_date > end:
            skipped += 1
            continue

        page_id = None
        query_id = None
        page_url = parsed.get("page")
        query_text = parsed.get("query")
        if page_url:
            page = get_or_create_page(
                session,
                user_id=user_id,
                property_id=prop.id,
                raw_url=page_url,
                site_url=prop.site_url,
                property_type=prop.property_type,
            )
            page_id = page.id
        if query_text:
            query = get_or_create_query(session, prop.id, query_text)
            query_id = query.id

        country = (parsed.get("country") or "").upper() or None
        device = (parsed.get("device") or "").upper() or None
        dedupe = metric_dedupe_key(
            prop.id, metric_date, search_type, group, page_id, query_id, country, device
        )
        prepared[dedupe] = GscDailyMetric(
            property_id=prop.id,
            metric_date=metric_date,
            search_type=search_type,
            dimension_group=group,
            page_id=page_id,
            query_id=query_id,
            country=country,
            device=device,
            clicks=int(row.get("clicks") or 0),
            impressions=int(row.get("impressions") or 0),
            ctr=float(row.get("ctr") or 0),
            position=float(row.get("position") or 0),
            data_state=classify_data_state(metric_date, today, fresh_days),
            dedupe_key=dedupe,
        )

    session.add_all(prepared.values())
    session.commit()
    return len(prepared), skipped


def run_sync(session: Session, job: GscSyncJob, client, settings: Settings, today: date | None = None) -> None:
    today = today or utcnow().date()
    prop = session.get(SearchConsoleProperty, job.property_id)
    if prop is None:
        job.status = "failed"
        job.error_message = "Propriedade não encontrada."
        job.finished_at = utcnow()
        session.commit()
        return

    job.status = "running"
    job.started_at = utcnow()
    job.progress = {"groups": [], "current": None}
    session.commit()

    warnings: list[str] = []
    try:
        for group in settings.dimension_groups:
            if group not in DIMENSION_GROUPS:
                raise GscApiError(f"Agrupamento configurado desconhecido: {group}")
            job.progress = {**(job.progress or {}), "current": group}
            session.commit()

            body = {
                "startDate": job.range_start.isoformat(),
                "endDate": job.range_end.isoformat(),
                "dimensions": DIMENSION_GROUPS[group],
                "searchType": settings.gsc_search_type,
                "dataState": "all",
            }
            rows, requests_made, truncated = collect_rows(
                client,
                prop.site_url,
                body,
                settings.gsc_row_limit,
                settings.gsc_max_rows_per_group,
            )
            written, skipped = _write_group(
                session,
                prop,
                group=group,
                rows=rows,
                search_type=settings.gsc_search_type,
                start=job.range_start,
                end=job.range_end,
                today=today,
                fresh_days=settings.gsc_fresh_days,
                user_id=prop.connection.user_id,
            )
            job.rows_upserted += written
            job.requests_made += requests_made
            completed = list((job.progress or {}).get("groups") or [])
            completed.append({"group": group, "rows": written, "requests": requests_made, "truncated": truncated})
            job.progress = {"groups": completed, "current": None}
            if truncated:
                warnings.append(
                    f"O corte {group} parou no limite de {settings.gsc_max_rows_per_group} linhas para proteger a cota."
                )
            if skipped:
                warnings.append(f"O corte {group} ignorou {skipped} linhas com formato inesperado.")
            session.commit()
            logger.info("gsc sync property=%s group=%s rows=%s requests=%s", prop.id, group, written, requests_made)

        job.status = "succeeded"
        job.warning = " ".join(warnings) or None
        job.finished_at = utcnow()
        session.commit()
    except Exception as exc:
        session.rollback()
        failed = session.get(GscSyncJob, job.id)
        if failed:
            failed.status = "failed"
            if isinstance(exc, GscApiError) and exc.status_code == 429:
                failed.error_message = "A cota do Search Console foi atingida. A coleta será tentada de novo mais tarde."
            elif isinstance(exc, GscApiError):
                failed.error_message = str(exc)
            else:
                failed.error_message = "A sincronização falhou antes de concluir todos os cortes."
                logger.exception("gsc sync failed job=%s", job.id)
            failed.finished_at = utcnow()
            session.commit()
