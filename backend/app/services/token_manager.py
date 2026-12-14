import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from app.clock import as_utc, utcnow
from app.config import Settings
from app.models import GoogleConnection
from app.services.crypto import TokenCipher
from app.services.gsc_client import (
    GoogleSearchConsoleClient,
    OAuthRevoked,
    refresh_access_token,
)
from app.services.rate_limit import MemoryRateLimiter, build_rate_limiter


def ensure_access_token(
    session: Session,
    connection: GoogleConnection,
    cipher: TokenCipher,
    settings: Settings,
    *,
    force: bool = False,
) -> str:
    expires = as_utc(connection.token_expires_at) if connection.token_expires_at else None
    still_valid = expires is not None and expires > utcnow() + timedelta(seconds=60)
    if not force and still_valid:
        return cipher.decrypt(connection.access_token_encrypted)

    refresh_token = cipher.decrypt(connection.refresh_token_encrypted)
    try:
        tokens = refresh_access_token(refresh_token, settings)
    except OAuthRevoked as exc:
        connection.status = "revoked"
        connection.status_detail = str(exc)
        connection.updated_at = utcnow()
        session.commit()
        raise

    connection.access_token_encrypted = cipher.encrypt(tokens.access_token)
    if tokens.refresh_token:
        connection.refresh_token_encrypted = cipher.encrypt(tokens.refresh_token)
    connection.token_expires_at = tokens.expires_at
    connection.status = "active"
    connection.status_detail = None
    connection.updated_at = utcnow()
    session.commit()
    return tokens.access_token


def build_client(
    session: Session,
    connection: GoogleConnection,
    settings: Settings | None = None,
    *,
    http=None,
    sleeper=None,
    rng=None,
    rate_limiter=None,
) -> GoogleSearchConsoleClient:
    from app.config import get_settings

    settings = settings or get_settings()
    cipher = _cipher_for(settings)

    def supplier(force: bool) -> str:
        return ensure_access_token(session, connection, cipher, settings, force=force)

    if rate_limiter is None:
        if settings.testing:
            rate_limiter = MemoryRateLimiter(settings.gsc_requests_per_minute, sleeper=lambda _s: None)
        else:
            rate_limiter = build_rate_limiter(settings.redis_url, settings.gsc_requests_per_minute, settings.testing)

    kwargs = {
        "rate_limiter": rate_limiter,
        "max_retries": settings.gsc_max_retries,
        "backoff_base": settings.gsc_backoff_base_seconds,
        "backoff_cap": settings.gsc_backoff_cap_seconds,
        "http": http,
    }
    if sleeper is not None:
        kwargs["sleeper"] = sleeper
    if rng is not None:
        kwargs["rng"] = rng
    return GoogleSearchConsoleClient(supplier, **kwargs)


def _cipher_for(settings: Settings) -> TokenCipher:
    from app.services.crypto import load_cipher

    return load_cipher(settings)


def user_id_of(connection: GoogleConnection) -> uuid.UUID:
    return connection.user_id
