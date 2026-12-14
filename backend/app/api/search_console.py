import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user, get_owned_domain, get_owned_project, get_owned_property
from app.models import (
    Domain,
    GscSyncJob,
    GoogleConnection,
    PropertyDomainLink,
    SearchConsoleProperty,
    User,
)
from app.schemas import DomainBrief, LinkIn, MetricsOut, PropertyOut, SyncIn, SyncJobOut
from app.services.dispatcher import queue_property_sync
from app.services.metrics_query import default_metric_range, fetch_metrics, has_successful_sync
from app.services.properties import link_domain, unlink_domain
from app.services.windows import resolve_dimension_group

router = APIRouter(prefix="/search-console", tags=["search-console"])


@router.get("/properties", response_model=list[PropertyOut])
def list_properties(
    project_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PropertyOut]:
    if project_id is not None:
        get_owned_project(project_id, user, db)
    query = (
        db.query(SearchConsoleProperty)
        .join(GoogleConnection, GoogleConnection.id == SearchConsoleProperty.connection_id)
        .filter(GoogleConnection.user_id == user.id)
        .order_by(SearchConsoleProperty.site_url.asc())
    )
    if project_id is not None:
        query = (
            query.join(PropertyDomainLink, PropertyDomainLink.property_id == SearchConsoleProperty.id)
            .join(Domain, Domain.id == PropertyDomainLink.domain_id)
            .filter(Domain.project_id == project_id)
            .distinct()
        )
    return [_property_out(db, item) for item in query.all()]


@router.post("/properties/{property_id}/links", response_model=PropertyOut)
def create_link(
    property_id: uuid.UUID,
    body: LinkIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PropertyOut:
    prop = get_owned_property(property_id, user, db)
    domain = get_owned_domain(body.domain_id, user, db)
    link_domain(db, prop, domain, linked_by="manual")
    db.refresh(prop)
    return _property_out(db, prop)


@router.delete("/properties/{property_id}/links/{domain_id}", response_model=PropertyOut)
def remove_link(
    property_id: uuid.UUID,
    domain_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PropertyOut:
    prop = get_owned_property(property_id, user, db)
    domain = get_owned_domain(domain_id, user, db)
    unlink_domain(db, prop, domain)
    db.refresh(prop)
    return _property_out(db, prop)


@router.post("/properties/{property_id}/sync", response_model=SyncJobOut, status_code=202)
def start_sync(
    property_id: uuid.UUID,
    body: SyncIn | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GscSyncJob:
    prop = get_owned_property(property_id, user, db)
    settings = get_settings()
    payload = body or SyncIn()
    try:
        return queue_property_sync(
            db,
            prop,
            trigger="manual",
            settings=settings,
            start=payload.start_date,
            end=payload.end_date,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/sync-jobs", response_model=list[SyncJobOut])
def list_jobs(
    property_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[GscSyncJob]:
    query = (
        db.query(GscSyncJob)
        .join(SearchConsoleProperty, SearchConsoleProperty.id == GscSyncJob.property_id)
        .join(GoogleConnection, GoogleConnection.id == SearchConsoleProperty.connection_id)
        .filter(GoogleConnection.user_id == user.id)
    )
    if property_id is not None:
        get_owned_property(property_id, user, db)
        query = query.filter(GscSyncJob.property_id == property_id)
    return query.order_by(GscSyncJob.created_at.desc()).limit(30).all()


@router.get("/sync-jobs/{job_id}", response_model=SyncJobOut)
def get_job(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GscSyncJob:
    job = db.get(GscSyncJob, job_id)
    if job is None or job.property.connection.user_id != user.id:
        raise HTTPException(status_code=404, detail="Sincronização não encontrada.")
    return job


@router.get("/properties/{property_id}/metrics", response_model=MetricsOut)
def property_metrics(
    property_id: uuid.UUID,
    group: str = Query(default="date"),
    start_date: date | None = None,
    end_date: date | None = None,
    country: str | None = None,
    device: str | None = None,
    q: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MetricsOut:
    prop = get_owned_property(property_id, user, db)
    settings = get_settings()
    today = utcnow().date()
    if start_date is None and end_date is None:
        start_date, end_date = default_metric_range(today)
    elif start_date is None or end_date is None:
        raise HTTPException(status_code=422, detail="Informe a data inicial e a data final.")
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="A data inicial não pode ser posterior à data final.")
    try:
        dimension_group = resolve_dimension_group(group, country, device)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    connected = prop.connection.status == "active"
    synced = has_successful_sync(db, prop.id)
    if not synced:
        return MetricsOut(
            property_id=prop.id,
            site_url=prop.site_url,
            property_type=prop.property_type,
            group=group,
            dimension_group=dimension_group,
            start_date=start_date,
            end_date=end_date,
            connected=connected,
            has_successful_sync=False,
            includes_fresh_data=False,
            rows=[],
            total=0,
            limit=limit,
            offset=offset,
            totals=None,
        )

    payload = fetch_metrics(
        db,
        property_id=prop.id,
        search_type=settings.gsc_search_type,
        group=group,
        dimension_group=dimension_group,
        start=start_date,
        end=end_date,
        country=country,
        device=device,
        q=q,
        limit=limit,
        offset=offset,
    )
    return MetricsOut(
        property_id=prop.id,
        site_url=prop.site_url,
        property_type=prop.property_type,
        group=group,
        dimension_group=dimension_group,
        start_date=start_date,
        end_date=end_date,
        connected=connected,
        has_successful_sync=True,
        includes_fresh_data=payload["includes_fresh_data"],
        rows=payload["rows"],
        total=payload["total"],
        limit=limit,
        offset=offset,
        totals=payload["totals"],
    )


def _property_out(db: Session, prop: SearchConsoleProperty) -> PropertyOut:
    links = (
        db.query(PropertyDomainLink)
        .filter(PropertyDomainLink.property_id == prop.id)
        .all()
    )
    domains = [
        DomainBrief(
            id=link.domain.id,
            hostname=link.domain.hostname,
            project_id=link.domain.project_id,
            linked_by=link.linked_by,
        )
        for link in links
    ]
    last_success = (
        db.query(GscSyncJob)
        .filter(GscSyncJob.property_id == prop.id, GscSyncJob.status == "succeeded")
        .order_by(GscSyncJob.finished_at.desc())
        .first()
    )
    last_any = (
        db.query(GscSyncJob)
        .filter(GscSyncJob.property_id == prop.id)
        .order_by(GscSyncJob.created_at.desc())
        .first()
    )
    return PropertyOut(
        id=prop.id,
        site_url=prop.site_url,
        property_type=prop.property_type,
        permission_level=prop.permission_level,
        is_listed=prop.is_listed,
        linked_domains=domains,
        last_job_status=last_any.status if last_any else None,
        last_successful_sync_at=last_success.finished_at if last_success else None,
    )
