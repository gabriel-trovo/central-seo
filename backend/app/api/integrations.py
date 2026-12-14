import secrets
import uuid
from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clock import as_utc, utcnow
from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user
from app.models import GoogleConnection, GoogleOAuthState, SearchConsoleProperty, SeoPage, User
from app.schemas import AuthorizeOut, ConnectionOut, IntegrationStatusOut, PublicSettingsOut
from app.services.crypto import load_cipher
from app.services.gsc_client import OAuthError, authorization_url, exchange_authorization_code
from app.services.properties import import_sites
from app.services.token_manager import build_client

router = APIRouter(tags=["integrations"])


@router.get("/settings", response_model=PublicSettingsOut)
def public_settings() -> PublicSettingsOut:
    settings = get_settings()
    return PublicSettingsOut(
        backfill_days=settings.gsc_backfill_days,
        refresh_days=settings.gsc_refresh_days,
        fresh_days=settings.gsc_fresh_days,
        requests_per_minute=settings.gsc_requests_per_minute,
        row_limit=settings.gsc_row_limit,
        max_rows_per_group=settings.gsc_max_rows_per_group,
        max_urls_per_project=settings.max_urls_per_project,
        manual_max_range_days=settings.gsc_manual_max_range_days,
        search_type=settings.gsc_search_type,
        dimension_groups=settings.dimension_groups,
        oauth_configured=settings.oauth_configured,
        scope=settings.gsc_scope,
    )


@router.get("/integrations/google/status", response_model=IntegrationStatusOut)
def google_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> IntegrationStatusOut:
    settings = get_settings()
    connections = (
        db.query(GoogleConnection)
        .filter(GoogleConnection.user_id == user.id)
        .order_by(GoogleConnection.created_at.desc())
        .all()
    )
    payload = [_connection_out(db, item) for item in connections]
    return IntegrationStatusOut(
        oauth_configured=settings.oauth_configured,
        gsc_connected=any(item.status == "active" for item in connections),
        connections=payload,
    )


@router.get("/integrations/google/authorize", response_model=AuthorizeOut)
def google_authorize(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> AuthorizeOut:
    settings = get_settings()
    if not settings.oauth_configured:
        raise HTTPException(
            status_code=400,
            detail="Credenciais OAuth não configuradas no servidor. Defina GOOGLE_CLIENT_ID e GOOGLE_CLIENT_SECRET.",
        )
    state = secrets.token_urlsafe(32)
    db.add(
        GoogleOAuthState(
            user_id=user.id,
            state=state,
            expires_at=utcnow() + timedelta(minutes=10),
        )
    )
    db.commit()
    return AuthorizeOut(authorization_url=authorization_url(state, settings))


@router.get("/integrations/google/callback")
def google_callback(code: str | None = None, state: str | None = None, db: Session = Depends(get_db)):
    settings = get_settings()
    if not state:
        return _front(settings, erro="Estado OAuth ausente.")
    row = db.query(GoogleOAuthState).filter(GoogleOAuthState.state == state).one_or_none()
    if row is None or as_utc(row.expires_at) < utcnow():
        if row is not None:
            db.delete(row)
            db.commit()
        return _front(settings, erro="O estado OAuth expirou. Comece a conexão de novo.")
    user_id = row.user_id
    db.delete(row)
    db.commit()
    if not code:
        return _front(settings, erro="O Google não autorizou a leitura do Search Console.")
    try:
        tokens = exchange_authorization_code(code, settings)
        cipher = load_cipher(settings)
    except (OAuthError, RuntimeError) as exc:
        return _front(settings, erro=str(exc))

    connection = GoogleConnection(
        user_id=user_id,
        scopes=tokens.scopes or settings.gsc_scope,
        access_token_encrypted=cipher.encrypt(tokens.access_token),
        refresh_token_encrypted=cipher.encrypt(tokens.refresh_token or ""),
        token_expires_at=tokens.expires_at,
        status="active",
    )
    db.add(connection)
    db.commit()
    db.refresh(connection)
    try:
        client = build_client(db, connection, settings)
        try:
            sites = client.list_sites()
        finally:
            client.close()
        import_sites(db, connection, sites)
    except Exception as exc:
        connection.status = "error"
        connection.status_detail = str(exc)[:500]
        db.commit()
        return _front(settings, erro="A conta conectou, mas a lista de propriedades falhou. Tente importar de novo.")
    return _front(settings, conectado="1")


@router.post("/integrations/google/connections/{connection_id}/import", response_model=IntegrationStatusOut)
def import_connection(
    connection_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IntegrationStatusOut:
    connection = _owned_connection(connection_id, user, db)
    settings = get_settings()
    try:
        client = build_client(db, connection, settings)
        try:
            sites = client.list_sites()
        finally:
            client.close()
        import_sites(db, connection, sites)
        connection.status = "active"
        connection.status_detail = None
        db.commit()
    except Exception as exc:
        connection.status = "error"
        connection.status_detail = str(exc)[:500]
        db.commit()
        raise HTTPException(status_code=502, detail=connection.status_detail) from exc
    return google_status(user, db)


@router.delete("/integrations/google/connections/{connection_id}", status_code=204)
def delete_connection(
    connection_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    connection = _owned_connection(connection_id, user, db)
    prop_ids = [
        row[0]
        for row in db.query(SearchConsoleProperty.id).filter(SearchConsoleProperty.connection_id == connection.id).all()
    ]
    if prop_ids:
        db.query(SeoPage).filter(SeoPage.property_id.in_(prop_ids), SeoPage.project_id.is_(None)).delete(
            synchronize_session=False
        )
        db.query(SeoPage).filter(SeoPage.property_id.in_(prop_ids)).update(
            {SeoPage.property_id: None}, synchronize_session=False
        )
    db.delete(connection)
    db.commit()


def _owned_connection(connection_id: uuid.UUID, user: User, db: Session) -> GoogleConnection:
    connection = db.get(GoogleConnection, connection_id)
    if connection is None or connection.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conexão não encontrada.")
    return connection


def _connection_out(db: Session, connection: GoogleConnection) -> ConnectionOut:
    count = (
        db.query(SearchConsoleProperty)
        .filter(SearchConsoleProperty.connection_id == connection.id, SearchConsoleProperty.is_listed.is_(True))
        .count()
    )
    return ConnectionOut(
        id=connection.id,
        status=connection.status,
        status_detail=connection.status_detail,
        scopes=connection.scopes,
        created_at=connection.created_at,
        property_count=count,
    )


def _front(settings, **params) -> RedirectResponse:
    return RedirectResponse(f"{settings.frontend_url}/integracoes?{urlencode(params)}", status_code=302)
