import hashlib
import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.clock import utcnow
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    projects: Mapped[list["Project"]] = relationship(back_populates="owner")
    connections: Mapped[list["GoogleConnection"]] = relationship(back_populates="user")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    owner: Mapped[User] = relationship(back_populates="projects")
    domains: Mapped[list["Domain"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    pages: Mapped[list["SeoPage"]] = relationship(back_populates="project")


class Domain(Base):
    __tablename__ = "domains"
    __table_args__ = (UniqueConstraint("project_id", "hostname", name="uq_domains_project_hostname"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    hostname: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="domains")
    pages: Mapped[list["SeoPage"]] = relationship(back_populates="domain")


class GoogleConnection(Base):
    __tablename__ = "google_connections"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scopes: Mapped[str] = mapped_column(Text)
    access_token_encrypted: Mapped[str] = mapped_column(Text)
    refresh_token_encrypted: Mapped[str] = mapped_column(Text)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    status_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="connections")
    properties: Mapped[list["SearchConsoleProperty"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )


class GoogleOAuthState(Base):
    __tablename__ = "google_oauth_states"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    state: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SearchConsoleProperty(Base):
    __tablename__ = "search_console_properties"
    __table_args__ = (UniqueConstraint("connection_id", "site_url", name="uq_gsc_property_site"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("google_connections.id", ondelete="CASCADE"), index=True
    )
    site_url: Mapped[str] = mapped_column(Text)
    property_type: Mapped[str] = mapped_column(String(32))
    permission_level: Mapped[str] = mapped_column(String(64))
    is_listed: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    connection: Mapped[GoogleConnection] = relationship(back_populates="properties")
    domain_links: Mapped[list["PropertyDomainLink"]] = relationship(
        back_populates="property", cascade="all, delete-orphan"
    )
    exclusions: Mapped[list["PropertyDomainExclusion"]] = relationship(
        back_populates="property", cascade="all, delete-orphan"
    )
    queries: Mapped[list["SeoQuery"]] = relationship(back_populates="property", cascade="all, delete-orphan")
    metrics: Mapped[list["GscDailyMetric"]] = relationship(back_populates="property", cascade="all, delete-orphan")
    jobs: Mapped[list["GscSyncJob"]] = relationship(back_populates="property", cascade="all, delete-orphan")


class PropertyDomainLink(Base):
    __tablename__ = "property_domain_links"
    __table_args__ = (UniqueConstraint("property_id", "domain_id", name="uq_property_domain_link"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("search_console_properties.id", ondelete="CASCADE"), index=True
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("domains.id", ondelete="CASCADE"), index=True)
    linked_by: Mapped[str] = mapped_column(String(16), default="auto")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    property: Mapped[SearchConsoleProperty] = relationship(back_populates="domain_links")
    domain: Mapped[Domain] = relationship()


class PropertyDomainExclusion(Base):
    __tablename__ = "property_domain_exclusions"
    __table_args__ = (UniqueConstraint("property_id", "domain_id", name="uq_property_domain_exclusion"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("search_console_properties.id", ondelete="CASCADE"), index=True
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("domains.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    property: Mapped[SearchConsoleProperty] = relationship(back_populates="exclusions")


class SeoPage(Base):
    __tablename__ = "seo_pages"
    __table_args__ = (
        UniqueConstraint("page_key", name="uq_seo_pages_page_key"),
        Index("ix_seo_pages_project_id", "project_id"),
        Index("ix_seo_pages_domain_id", "domain_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    domain_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("domains.id", ondelete="CASCADE"), nullable=True
    )
    property_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("search_console_properties.id", ondelete="SET NULL"), nullable=True
    )
    url: Mapped[str] = mapped_column(Text)
    page_key: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(32), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped[Project | None] = relationship(back_populates="pages")
    domain: Mapped[Domain | None] = relationship(back_populates="pages")


class SeoQuery(Base):
    __tablename__ = "seo_queries"
    __table_args__ = (UniqueConstraint("property_id", "query_hash", name="uq_seo_queries_property_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("search_console_properties.id", ondelete="CASCADE"), index=True
    )
    query_text: Mapped[str] = mapped_column(Text)
    query_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    property: Mapped[SearchConsoleProperty] = relationship(back_populates="queries")


class GscDailyMetric(Base):
    __tablename__ = "gsc_daily_metrics"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_gsc_daily_metrics_dedupe"),
        Index("ix_gsc_metrics_property_group_date", "property_id", "dimension_group", "search_type", "metric_date"),
        Index("ix_gsc_metrics_page_date", "page_id", "metric_date"),
        Index("ix_gsc_metrics_query_date", "query_id", "metric_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("search_console_properties.id", ondelete="CASCADE"), index=True
    )
    metric_date: Mapped[date] = mapped_column(Date, index=True)
    search_type: Mapped[str] = mapped_column(String(32), default="web")
    dimension_group: Mapped[str] = mapped_column(String(32))
    page_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("seo_pages.id", ondelete="SET NULL"), nullable=True)
    query_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("seo_queries.id", ondelete="SET NULL"), nullable=True
    )
    country: Mapped[str | None] = mapped_column(String(8), nullable=True)
    device: Mapped[str | None] = mapped_column(String(16), nullable=True)
    clicks: Mapped[int] = mapped_column(BigInteger, default=0)
    impressions: Mapped[int] = mapped_column(BigInteger, default=0)
    ctr: Mapped[float] = mapped_column(Float, default=0)
    position: Mapped[float] = mapped_column(Float, default=0)
    data_state: Mapped[str] = mapped_column(String(16), default="final")
    dedupe_key: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    property: Mapped[SearchConsoleProperty] = relationship(back_populates="metrics")
    page: Mapped[SeoPage | None] = relationship()
    query: Mapped[SeoQuery | None] = relationship()


class GscSyncJob(Base):
    __tablename__ = "gsc_sync_jobs"
    __table_args__ = (Index("ix_gsc_sync_jobs_property_created", "property_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("search_console_properties.id", ondelete="CASCADE"), index=True
    )
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    range_start: Mapped[date] = mapped_column(Date)
    range_end: Mapped[date] = mapped_column(Date)
    rows_upserted: Mapped[int] = mapped_column(BigInteger, default=0)
    requests_made: Mapped[int] = mapped_column(BigInteger, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    warning: Mapped[str | None] = mapped_column(Text, nullable=True)
    progress: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    property: Mapped[SearchConsoleProperty] = relationship(back_populates="jobs")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
