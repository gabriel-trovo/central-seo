from sqlalchemy.orm import Session

from app.models import (
    Domain,
    Project,
    PropertyDomainExclusion,
    PropertyDomainLink,
    SearchConsoleProperty,
    SeoPage,
)
from app.services.matching import SiteEntry, hostname_matches_property, url_matches_property


def import_sites(session: Session, connection, sites: list[SiteEntry]) -> list[SearchConsoleProperty]:
    existing_rows = (
        session.query(SearchConsoleProperty).filter(SearchConsoleProperty.connection_id == connection.id).all()
    )
    existing = {item.site_url: item for item in existing_rows}
    seen: set[str] = set()
    properties: list[SearchConsoleProperty] = []

    for site in sites:
        seen.add(site.site_url)
        current = existing.get(site.site_url)
        if current is None:
            current = SearchConsoleProperty(
                connection_id=connection.id,
                site_url=site.site_url,
                property_type=site.property_type,
                permission_level=site.permission_level,
                is_listed=True,
            )
            session.add(current)
            session.flush()
        else:
            current.permission_level = site.permission_level
            current.property_type = site.property_type
            current.is_listed = True
        properties.append(current)

    for site_url, current in existing.items():
        if site_url not in seen:
            current.is_listed = False

    session.flush()
    for prop in properties:
        if prop.is_listed:
            autolink_property(session, connection.user_id, prop)
    session.commit()
    return properties


def autolink_property(session: Session, user_id, prop: SearchConsoleProperty) -> None:
    domains = session.query(Domain).join(Project).filter(Project.owner_id == user_id).all()
    excluded = {
        item.domain_id
        for item in session.query(PropertyDomainExclusion).filter(PropertyDomainExclusion.property_id == prop.id)
    }
    linked = {
        item.domain_id
        for item in session.query(PropertyDomainLink).filter(PropertyDomainLink.property_id == prop.id)
    }
    for domain in domains:
        if domain.id in excluded:
            continue
        if not hostname_matches_property(domain.hostname, prop.site_url, prop.property_type):
            continue
        if domain.id not in linked:
            session.add(PropertyDomainLink(property_id=prop.id, domain_id=domain.id, linked_by="auto"))
        _attach_pages(session, prop, domain)
    session.flush()


def link_domain(session: Session, prop: SearchConsoleProperty, domain: Domain, linked_by: str = "manual") -> None:
    exclusion = (
        session.query(PropertyDomainExclusion)
        .filter(
            PropertyDomainExclusion.property_id == prop.id,
            PropertyDomainExclusion.domain_id == domain.id,
        )
        .one_or_none()
    )
    if exclusion:
        session.delete(exclusion)
    exists = (
        session.query(PropertyDomainLink)
        .filter(PropertyDomainLink.property_id == prop.id, PropertyDomainLink.domain_id == domain.id)
        .one_or_none()
    )
    if not exists:
        session.add(PropertyDomainLink(property_id=prop.id, domain_id=domain.id, linked_by=linked_by))
    _attach_pages(session, prop, domain)
    session.commit()


def unlink_domain(session: Session, prop: SearchConsoleProperty, domain: Domain) -> None:
    link = (
        session.query(PropertyDomainLink)
        .filter(PropertyDomainLink.property_id == prop.id, PropertyDomainLink.domain_id == domain.id)
        .one_or_none()
    )
    if link:
        session.delete(link)
    exclusion = (
        session.query(PropertyDomainExclusion)
        .filter(
            PropertyDomainExclusion.property_id == prop.id,
            PropertyDomainExclusion.domain_id == domain.id,
        )
        .one_or_none()
    )
    if not exclusion:
        session.add(PropertyDomainExclusion(property_id=prop.id, domain_id=domain.id))
    session.commit()


def _attach_pages(session: Session, prop: SearchConsoleProperty, domain: Domain) -> None:
    pages = session.query(SeoPage).filter(SeoPage.domain_id == domain.id).all()
    for page in pages:
        if page.property_id is None and url_matches_property(page.url, prop.site_url, prop.property_type):
            page.property_id = prop.id


def relink_user_domains(session: Session, user_id) -> None:
    from app.models import GoogleConnection

    connections = session.query(GoogleConnection).filter(GoogleConnection.user_id == user_id).all()
    for connection in connections:
        for prop in connection.properties:
            if prop.is_listed:
                autolink_property(session, user_id, prop)
    session.commit()
