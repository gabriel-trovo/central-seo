"""Seed the local database with fictitious Search Console data.

Lets you explore the dashboard without Google credentials. Nothing here is real:
the site is example.com and every number comes from a seeded random generator.

The script does not write rows by hand. It feeds a synthetic API client into the
same `run_sync` pipeline the real collector uses, so what you see on screen went
through pagination, deduplication, page/query cataloguing and fresh-data marking.

Usage (from the `backend` folder):

    python -m scripts.seed_demo

Then sign in with demo@example.com / demo-password-123.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta
from pathlib import Path

from app.clock import utcnow
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models import Domain, GoogleConnection, GscSyncJob, Project, User
from app.security import hash_password
from app.services.crypto import load_cipher
from app.services.gsc_sync import run_sync
from app.services.matching import SiteEntry
from app.services.properties import import_sites

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo-password-123"
SITE = "https://www.example.com"

# (path, share of traffic, typical position)
PAGES = [
    ("/", 0.22, 6.1),
    ("/pricing/", 0.17, 4.3),
    ("/guides/technical-seo-checklist/", 0.14, 7.8),
    ("/guides/structured-data/", 0.11, 9.4),
    ("/compare/plans/", 0.10, 5.2),
    ("/locations/sao-paulo/", 0.08, 3.9),
    ("/locations/lisbon/", 0.06, 8.7),
    ("/blog/core-web-vitals/", 0.05, 11.6),
    ("/blog/llms-txt/", 0.04, 12.9),
    ("/contact/", 0.03, 2.4),
]

QUERIES = [
    ("example pricing", 0.16, 3.8),
    ("technical seo checklist", 0.13, 8.2),
    ("structured data guide", 0.11, 9.9),
    ("example plans compare", 0.10, 4.6),
    ("example sao paulo", 0.09, 3.1),
    ("core web vitals explained", 0.08, 12.4),
    ("what is llms.txt", 0.07, 13.5),
    ("example lisbon", 0.06, 8.3),
    ("example contact", 0.05, 2.2),
    ("faq schema example", 0.05, 10.8),
    ("example reviews", 0.05, 6.7),
    ("canonical tag guide", 0.05, 14.2),
]

COUNTRIES = [("bra", 0.62), ("prt", 0.17), ("usa", 0.13), ("irl", 0.08)]
DEVICES = [("MOBILE", 0.64), ("DESKTOP", 0.31), ("TABLET", 0.05)]


class SyntheticSearchConsole:
    """Stands in for the Search Console API client. Deterministic for a given seed."""

    def __init__(self, seed: int = 7) -> None:
        self._seed = seed
        self._cache: dict[tuple, list[dict]] = {}

    def close(self) -> None:
        return None

    def query_page(self, site_url: str, body: dict) -> dict:
        key = (body["startDate"], body["endDate"], tuple(body["dimensions"]))
        if key not in self._cache:
            self._cache[key] = self._rows(
                date.fromisoformat(body["startDate"]),
                date.fromisoformat(body["endDate"]),
                list(body["dimensions"]),
            )
        rows = self._cache[key]
        start = body.get("startRow", 0)
        return {"rows": rows[start : start + body["rowLimit"]]}

    def _daily_impressions(self, day: date, origin: date) -> float:
        elapsed = (day - origin).days
        trend = 1800 * (1 + 0.012 * elapsed)
        weekday = {5: 0.72, 6: 0.68}.get(day.weekday(), 1.0)
        wave = 1 + 0.06 * math.sin(elapsed / 3.1)
        noise = random.Random(f"{self._seed}:{day}").uniform(0.93, 1.07)
        return trend * weekday * wave * noise

    def _rows(self, start: date, end: date, dimensions: list[str]) -> list[dict]:
        extra = dimensions[1:]
        axes = {
            "page": [(SITE + path, share, pos) for path, share, pos in PAGES],
            "query": QUERIES,
            "country": [(code, share, 0.0) for code, share in COUNTRIES],
            "device": [(name, share, 0.0) for name, share in DEVICES],
        }
        combos: list[tuple[list[str], float, float]] = [([], 1.0, 0.0)]
        for dimension in extra:
            combos = [
                (keys + [name], share * part, pos or position)
                for keys, share, position in combos
                for name, part, pos in axes[dimension]
            ]

        rows: list[dict] = []
        day = start
        while day <= end:
            total = self._daily_impressions(day, start)
            for keys, share, position in combos:
                rng = random.Random(f"{self._seed}:{day}:{'|'.join(keys)}")
                impressions = int(total * share * rng.uniform(0.85, 1.15))
                if impressions < 1:
                    continue
                position = (position or 7.4) * rng.uniform(0.9, 1.1)
                ctr = min(0.42, 0.34 / (position**0.92)) * rng.uniform(0.85, 1.15)
                clicks = int(round(impressions * ctr))
                rows.append(
                    {
                        "keys": [day.isoformat(), *keys],
                        "clicks": clicks,
                        "impressions": impressions,
                        "ctr": clicks / impressions,
                        "position": round(position, 2),
                    }
                )
            day += timedelta(days=1)
        return rows


def main() -> None:
    settings = get_settings()
    if not settings.database_url.startswith("sqlite"):
        raise SystemExit("seed_demo only runs against the local SQLite database.")
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)

    session = SessionLocal()
    try:
        if session.query(User).filter(User.email == DEMO_EMAIL).first():
            raise SystemExit(f"{DEMO_EMAIL} already exists. Delete backend/data/seo.db to seed again.")

        cipher = load_cipher(settings)
        user = User(email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD))
        project = Project(owner=user, name="Demo project")
        domains = [
            Domain(project=project, hostname="example.com"),
            Domain(project=project, hostname="www.example.com"),
        ]
        connection = GoogleConnection(
            user=user,
            scopes=settings.gsc_scope,
            access_token_encrypted=cipher.encrypt("demo-access-token"),
            refresh_token_encrypted=cipher.encrypt("demo-refresh-token"),
            token_expires_at=utcnow() + timedelta(days=3650),
            status="active",
            status_detail="Synthetic demo connection. It cannot reach Google.",
        )
        session.add_all([user, project, *domains, connection])
        session.commit()

        (prop,) = import_sites(
            session, connection, [SiteEntry("sc-domain:example.com", "siteOwner", "domain")]
        )

        today = utcnow().date()
        job = GscSyncJob(
            property_id=prop.id,
            trigger="manual",
            status="pending",
            range_start=today - timedelta(days=settings.gsc_backfill_days),
            range_end=today - timedelta(days=1),
        )
        session.add(job)
        session.commit()

        run_sync(session, job, SyntheticSearchConsole(), settings, today=today)
        session.refresh(job)
        if job.status != "succeeded":
            raise SystemExit(f"Seed sync ended as {job.status}: {job.error_message}")
        print(f"Seeded {job.rows_upserted} rows for {prop.site_url} ({job.range_start} to {job.range_end}).")
        print(f"Sign in with {DEMO_EMAIL} / {DEMO_PASSWORD}")
    finally:
        session.close()


if __name__ == "__main__":
    main()
