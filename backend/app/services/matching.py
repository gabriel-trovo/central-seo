"""Regras puras de identificação e associação de propriedades do Search Console."""

from urllib.parse import urlsplit, urlunsplit
from dataclasses import dataclass


@dataclass(frozen=True)
class SiteEntry:
    site_url: str
    permission_level: str
    property_type: str


def property_type_from_site_url(site_url: str) -> str:
    if site_url.startswith("sc-domain:"):
        return "domain"
    return "url_prefix"


def parse_site_list(payload: dict) -> list[SiteEntry]:
    entries = payload.get("siteEntry") or []
    parsed: list[SiteEntry] = []
    for entry in entries:
        site_url = entry.get("siteUrl")
        if not site_url:
            continue
        parsed.append(
            SiteEntry(
                site_url=site_url,
                permission_level=entry.get("permissionLevel") or "unknown",
                property_type=property_type_from_site_url(site_url),
            )
        )
    return parsed


def domain_of_property(site_url: str, property_type: str) -> str:
    if property_type == "domain":
        return site_url[len("sc-domain:") :].strip(".").lower()
    return (urlsplit(site_url).hostname or "").lower()


def hostname_matches_property(hostname: str, site_url: str, property_type: str) -> bool:
    host = hostname.strip(".").lower()
    if not host:
        return False
    if property_type == "domain":
        domain = domain_of_property(site_url, property_type)
        return bool(domain) and (host == domain or host.endswith("." + domain))
    prop_host = domain_of_property(site_url, property_type)
    return bool(prop_host) and host == prop_host


def url_matches_prefix(page_url: str, site_url: str) -> bool:
    prefix = site_url if site_url.endswith("/") else site_url + "/"
    if page_url.startswith(prefix):
        return True
    return page_url.rstrip("/") == site_url.rstrip("/")


def url_matches_property(page_url: str, site_url: str, property_type: str) -> bool:
    if property_type == "domain":
        host = (urlsplit(page_url).hostname or "").lower()
        return hostname_matches_property(host, site_url, property_type)
    return url_matches_prefix(page_url, site_url)


def normalize_hostname(value: str) -> str:
    raw = value.strip().lower()
    if "://" in raw:
        raw = urlsplit(raw).hostname or ""
    raw = raw.split("/")[0].strip(".")
    if not raw or " " in raw or "." not in raw:
        raise ValueError("Informe um domínio válido, como exemplo.com.")
    return raw


def normalize_url(value: str) -> str:
    raw = value.strip()
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("A URL precisa começar com http:// ou https://.")
    netloc = parts.hostname.lower()
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    path = parts.path or "/"
    return urlunsplit((parts.scheme.lower(), netloc, path, parts.query, ""))


def best_domain_for_url(domains: list, url_host: str, site_url: str, property_type: str):
    candidates = []
    for domain in domains:
        hostname = domain.hostname
        if not hostname_matches_property(hostname, site_url, property_type):
            continue
        if url_host == hostname or url_host.endswith("." + hostname):
            candidates.append(domain)
    if not candidates:
        return None
    return max(candidates, key=lambda item: len(item.hostname))
