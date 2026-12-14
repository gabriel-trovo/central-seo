from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Central SEO"
    database_url: str = "sqlite+pysqlite:///./data/seo.db"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = ""
    token_encryption_key: str = ""
    data_dir: str = "./data"
    access_token_minutes: int = 60 * 24 * 7

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/integrations/google/callback"
    gsc_scope: str = "https://www.googleapis.com/auth/webmasters.readonly"
    frontend_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173"

    gsc_backfill_days: int = 28
    gsc_refresh_days: int = 5
    gsc_fresh_days: int = 3
    gsc_max_range_days: int = 31
    gsc_manual_max_range_days: int = 90
    gsc_retention_days: int = 480
    gsc_row_limit: int = 25000
    gsc_max_rows_per_group: int = 100000
    gsc_requests_per_minute: int = 60
    gsc_max_retries: int = 5
    gsc_backoff_base_seconds: float = 1.0
    gsc_backoff_cap_seconds: float = 60.0
    gsc_search_type: str = "web"
    gsc_dimension_groups: str = (
        "date,page,query,country,device,page_query,page_country,page_device,query_country,query_device"
    )

    max_urls_per_project: int = 1000
    sync_inline: bool = True
    testing: bool = False
    auto_create_schema: bool = True

    @field_validator("gsc_row_limit")
    @classmethod
    def cap_row_limit(cls, value: int) -> int:
        if value < 1 or value > 25000:
            raise ValueError("GSC_ROW_LIMIT deve ficar entre 1 e 25000.")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def dimension_groups(self) -> list[str]:
        return [item.strip() for item in self.gsc_dimension_groups.split(",") if item.strip()]

    @property
    def oauth_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def resolved_secret_key(self) -> str:
        if self.secret_key:
            return self.secret_key
        if self.database_url.startswith("sqlite"):
            return "dev-only-local-secret-change-me"
        raise RuntimeError("Defina SECRET_KEY no ambiente.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
