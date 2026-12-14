import uuid
from urllib.parse import urlsplit

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Domain, Project, SeoPage, SeoQuery, sha256_text
from app.services.keys import page_key_for
from app.services.matching import best_domain_for_url, normalize_url


def get_or_create_query(session: Session, property_id: uuid.UUID, query_text: str) -> SeoQuery:
    query_hash = sha256_text(query_text)
    existing = (
        session.query(SeoQuery)
        .filter(SeoQuery.property_id == property_id, SeoQuery.query_hash == query_hash)
        .one_or_none()
    )
    if existing:
        return existing
    created = SeoQuery(property_id=property_id, query_text=query_text, query_hash=query_hash)
    try:
        with session.begin_nested():
            session.add(created)
            session.flush()
    except IntegrityError:
        return (
            session.query(SeoQuery)
            .filter(SeoQuery.property_id == property_id, SeoQuery.query_hash == query_hash)
            .one()
        )
    return created


def get_or_create_page(
    session: Session,
    *,
    user_id: uuid.UUID,
    property_id: uuid.UUID,
    raw_url: str,
    site_url: str,
    property_type: str,
) -> SeoPage:
    try:
        stored_url = normalize_url(raw_url)
    except ValueError:
        stored_url = raw_url
    urls = list({raw_url, stored_url})

    owned = (
        session.query(SeoPage)
        .join(Project, SeoPage.project_id == Project.id)
        .filter(Project.owner_id == user_id, SeoPage.url.in_(urls))
        .one_or_none()
    )
    if owned:
        if owned.property_id is None:
            owned.property_id = property_id
        return owned

    existing = (
        session.query(SeoPage)
        .filter(SeoPage.property_id == property_id, SeoPage.url.in_(urls))
        .one_or_none()
    )
    if existing:
        return existing

    host = (urlsplit(stored_url).hostname or "").lower()
    domains = session.query(Domain).join(Project).filter(Project.owner_id == user_id).all()
    domain = best_domain_for_url(domains, host, site_url, property_type)
    project_id = domain.project_id if domain else None
    page = SeoPage(
        project_id=project_id,
        domain_id=domain.id if domain else None,
        property_id=property_id,
        url=stored_url,
        page_key=page_key_for(project_id, property_id, stored_url),
        source="search_console",
    )
    try:
        with session.begin_nested():
            session.add(page)
            session.flush()
    except IntegrityError:
        return session.query(SeoPage).filter(SeoPage.page_key == page.page_key).one()
    return page

