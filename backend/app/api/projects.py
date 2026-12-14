import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user, get_owned_domain, get_owned_project
from app.models import Domain, GoogleConnection, Project, PropertyDomainLink, SearchConsoleProperty, SeoPage, User
from app.schemas import (
    DomainIn,
    DomainOut,
    OverviewOut,
    PageIn,
    PageOut,
    ProjectIn,
    ProjectOut,
    UrlImportIn,
    UrlImportOut,
)
from app.services.keys import page_key_for
from app.services.matching import normalize_hostname, normalize_url
from app.services.properties import link_domain, relink_user_domains

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Project]:
    return db.query(Project).filter(Project.owner_id == user.id).order_by(Project.created_at.asc()).all()


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Project:
    project = Project(owner_id=user.id, name=body.name.strip())
    db.add(project)
    db.commit()
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    project = get_owned_project(project_id, user, db)
    db.delete(project)
    db.commit()


@router.get("/{project_id}/overview", response_model=OverviewOut)
def overview(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OverviewOut:
    project = get_owned_project(project_id, user, db)
    settings = get_settings()
    domains = db.query(func.count(Domain.id)).filter(Domain.project_id == project.id).scalar() or 0
    urls = db.query(func.count(SeoPage.id)).filter(SeoPage.project_id == project.id).scalar() or 0
    active = (
        db.query(GoogleConnection)
        .filter(GoogleConnection.user_id == user.id, GoogleConnection.status == "active")
        .count()
    )
    linked = (
        db.query(func.count(func.distinct(PropertyDomainLink.property_id)))
        .join(Domain, Domain.id == PropertyDomainLink.domain_id)
        .filter(Domain.project_id == project.id)
        .scalar()
        or 0
    )
    total_properties = (
        db.query(func.count(SearchConsoleProperty.id))
        .join(GoogleConnection, GoogleConnection.id == SearchConsoleProperty.connection_id)
        .filter(GoogleConnection.user_id == user.id, SearchConsoleProperty.is_listed.is_(True))
        .scalar()
        or 0
    )
    from app.models import GscSyncJob

    last_job = (
        db.query(GscSyncJob)
        .join(SearchConsoleProperty, SearchConsoleProperty.id == GscSyncJob.property_id)
        .join(PropertyDomainLink, PropertyDomainLink.property_id == SearchConsoleProperty.id)
        .join(Domain, Domain.id == PropertyDomainLink.domain_id)
        .filter(Domain.project_id == project.id, GscSyncJob.status == "succeeded")
        .order_by(GscSyncJob.finished_at.desc())
        .first()
    )
    return OverviewOut(
        project_id=project.id,
        domains=domains,
        urls=urls,
        gsc_connected=active > 0,
        oauth_configured=settings.oauth_configured,
        properties_linked=linked,
        properties_total=total_properties,
        last_successful_sync_at=last_job.finished_at if last_job else None,
    )


@router.get("/{project_id}/domains", response_model=list[DomainOut])
def list_domains(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DomainOut]:
    project = get_owned_project(project_id, user, db)
    domains = db.query(Domain).filter(Domain.project_id == project.id).order_by(Domain.hostname.asc()).all()
    return [_domain_out(db, domain) for domain in domains]


@router.post("/{project_id}/domains", response_model=DomainOut, status_code=201)
def create_domain(
    project_id: uuid.UUID,
    body: DomainIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DomainOut:
    project = get_owned_project(project_id, user, db)
    try:
        hostname = normalize_hostname(body.hostname)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    existing = (
        db.query(Domain).filter(Domain.project_id == project.id, Domain.hostname == hostname).one_or_none()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Esse domínio já está cadastrado no projeto.")
    domain = Domain(project_id=project.id, hostname=hostname)
    db.add(domain)
    db.commit()
    relink_user_domains(db, user.id)
    db.refresh(domain)
    return _domain_out(db, domain)


@router.delete("/domains/{domain_id}", status_code=204)
def delete_domain(
    domain_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    domain = get_owned_domain(domain_id, user, db)
    db.query(SeoPage).filter(SeoPage.domain_id == domain.id).delete(synchronize_session=False)
    db.delete(domain)
    db.commit()


@router.get("/domains/{domain_id}/pages", response_model=list[PageOut])
def list_pages(
    domain_id: uuid.UUID,
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SeoPage]:
    domain = get_owned_domain(domain_id, user, db)
    query = db.query(SeoPage).filter(SeoPage.domain_id == domain.id)
    if q:
        query = query.filter(SeoPage.url.contains(q.strip()))
    return query.order_by(SeoPage.url.asc()).offset(offset).limit(limit).all()


@router.post("/domains/{domain_id}/pages", response_model=PageOut, status_code=201)
def create_page(
    domain_id: uuid.UUID,
    body: PageIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SeoPage:
    domain = get_owned_domain(domain_id, user, db)
    page = _create_page(db, domain, body.url)
    db.commit()
    relink_user_domains(db, user.id)
    _link_page_properties(db, page, domain)
    db.commit()
    db.refresh(page)
    return page


@router.delete("/pages/{page_id}", status_code=204)
def delete_page(
    page_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    page = db.get(SeoPage, page_id)
    if page is None or page.project is None or page.project.owner_id != user.id:
        raise HTTPException(status_code=404, detail="URL não encontrada.")
    db.delete(page)
    db.commit()


@router.post("/{project_id}/urls/import", response_model=UrlImportOut)
def import_urls(
    project_id: uuid.UUID,
    body: UrlImportIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UrlImportOut:
    project = get_owned_project(project_id, user, db)
    settings = get_settings()
    rejected: list[dict] = []
    normalized: list[str] = []
    for raw in body.urls:
        text = raw.strip()
        if not text:
            continue
        try:
            normalized.append(normalize_url(text))
        except ValueError as exc:
            rejected.append({"url": text, "reason": str(exc)})
    unique = list(dict.fromkeys(normalized))
    if not unique and rejected:
        raise HTTPException(status_code=422, detail="Nenhuma URL válida para importar.")
    existing_urls = {
        row[0]
        for row in db.query(SeoPage.url).filter(SeoPage.project_id == project.id, SeoPage.url.in_(unique)).all()
    }
    to_create = [url for url in unique if url not in existing_urls]
    current = db.query(func.count(SeoPage.id)).filter(SeoPage.project_id == project.id).scalar() or 0
    if current + len(to_create) > settings.max_urls_per_project:
        raise HTTPException(
            status_code=422,
            detail=f"O projeto aceita até {settings.max_urls_per_project} URLs.",
        )

    created_domains = 0
    created_pages = 0
    domains = {
        item.hostname: item for item in db.query(Domain).filter(Domain.project_id == project.id).all()
    }
    for url in to_create:
        hostname = normalize_hostname(url)
        domain = domains.get(hostname)
        if domain is None:
            domain = Domain(project_id=project.id, hostname=hostname)
            db.add(domain)
            db.flush()
            domains[hostname] = domain
            created_domains += 1
        db.add(
            SeoPage(
                project_id=project.id,
                domain_id=domain.id,
                url=url,
                page_key=page_key_for(project.id, None, url),
                source="manual",
            )
        )
        created_pages += 1
    db.commit()
    relink_user_domains(db, user.id)
    for domain in domains.values():
        for page in db.query(SeoPage).filter(SeoPage.domain_id == domain.id, SeoPage.property_id.is_(None)).all():
            _link_page_properties(db, page, domain)
    db.commit()
    return UrlImportOut(
        created_domains=created_domains,
        created_pages=created_pages,
        existing_pages=len(existing_urls),
        rejected=rejected,
    )


def _create_page(db: Session, domain: Domain, raw_url: str) -> SeoPage:
    settings = get_settings()
    try:
        url = normalize_url(raw_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if normalize_hostname(url) != domain.hostname:
        raise HTTPException(status_code=422, detail="A URL não pertence a este domínio.")
    current = db.query(func.count(SeoPage.id)).filter(SeoPage.project_id == domain.project_id).scalar() or 0
    if current >= settings.max_urls_per_project:
        raise HTTPException(status_code=422, detail=f"O projeto aceita até {settings.max_urls_per_project} URLs.")
    existing = db.query(SeoPage).filter(SeoPage.project_id == domain.project_id, SeoPage.url == url).one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Essa URL já está cadastrada.")
    page = SeoPage(
        project_id=domain.project_id,
        domain_id=domain.id,
        url=url,
        page_key=page_key_for(domain.project_id, None, url),
        source="manual",
    )
    db.add(page)
    db.flush()
    return page


def _link_page_properties(db: Session, page: SeoPage, domain: Domain) -> None:
    from app.services.matching import url_matches_property

    links = db.query(PropertyDomainLink).filter(PropertyDomainLink.domain_id == domain.id).all()
    matches = [
        link.property
        for link in links
        if url_matches_property(page.url, link.property.site_url, link.property.property_type)
    ]
    if not matches or page.property_id is not None:
        return
    matches.sort(key=lambda prop: 0 if prop.property_type == "url_prefix" else 1)
    page.property_id = matches[0].id


def _domain_out(db: Session, domain: Domain) -> DomainOut:
    count = db.query(func.count(SeoPage.id)).filter(SeoPage.domain_id == domain.id).scalar() or 0
    return DomainOut(id=domain.id, hostname=domain.hostname, url_count=count, created_at=domain.created_at)
