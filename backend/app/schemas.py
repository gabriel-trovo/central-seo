import uuid
from datetime import date as Date
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr

    model_config = {"from_attributes": True}


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DomainIn(BaseModel):
    hostname: str


class DomainOut(BaseModel):
    id: uuid.UUID
    hostname: str
    url_count: int
    created_at: datetime


class PageIn(BaseModel):
    url: str


class PageOut(BaseModel):
    id: uuid.UUID
    url: str
    source: str
    created_at: datetime

    model_config = {"from_attributes": True}


class UrlImportIn(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=1000)


class UrlImportOut(BaseModel):
    created_domains: int
    created_pages: int
    existing_pages: int
    rejected: list[dict]


class OverviewOut(BaseModel):
    project_id: uuid.UUID
    domains: int
    urls: int
    gsc_connected: bool
    oauth_configured: bool
    properties_linked: int
    properties_total: int
    last_successful_sync_at: datetime | None


class ConnectionOut(BaseModel):
    id: uuid.UUID
    status: str
    status_detail: str | None
    scopes: str
    created_at: datetime
    property_count: int


class IntegrationStatusOut(BaseModel):
    oauth_configured: bool
    gsc_connected: bool
    connections: list[ConnectionOut]


class AuthorizeOut(BaseModel):
    authorization_url: str


class DomainBrief(BaseModel):
    id: uuid.UUID
    hostname: str
    project_id: uuid.UUID
    linked_by: str


class PropertyOut(BaseModel):
    id: uuid.UUID
    site_url: str
    property_type: str
    permission_level: str
    is_listed: bool
    linked_domains: list[DomainBrief]
    last_job_status: str | None
    last_successful_sync_at: datetime | None


class LinkIn(BaseModel):
    domain_id: uuid.UUID


class SyncIn(BaseModel):
    start_date: Date | None = None
    end_date: Date | None = None


class SyncJobOut(BaseModel):
    id: uuid.UUID
    property_id: uuid.UUID
    trigger: str
    status: str
    range_start: Date
    range_end: Date
    rows_upserted: int
    requests_made: int
    error_message: str | None
    warning: str | None
    progress: dict | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class MetricRowOut(BaseModel):
    date: Date | None = None
    page_url: str | None = None
    query: str | None = None
    country: str | None = None
    device: str | None = None
    clicks: int
    impressions: int
    ctr: float
    position: float
    data_state: str | None = None


class MetricTotalsOut(BaseModel):
    clicks: int
    impressions: int
    ctr: float
    position: float


class MetricsOut(BaseModel):
    property_id: uuid.UUID
    site_url: str
    property_type: str
    group: str
    dimension_group: str
    start_date: Date
    end_date: Date
    connected: bool
    has_successful_sync: bool
    includes_fresh_data: bool
    position_kind: str = "search_console_average"
    rows: list[MetricRowOut]
    total: int
    limit: int
    offset: int
    totals: MetricTotalsOut | None


class PublicSettingsOut(BaseModel):
    backfill_days: int
    refresh_days: int
    fresh_days: int
    requests_per_minute: int
    row_limit: int
    max_rows_per_group: int
    max_urls_per_project: int
    manual_max_range_days: int
    search_type: str
    dimension_groups: list[str]
    oauth_configured: bool
    scope: str
