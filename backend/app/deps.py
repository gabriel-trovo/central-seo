import uuid

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

import jwt

from app.config import get_settings
from app.database import get_db
from app.models import Domain, Project, SearchConsoleProperty, User
from app.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Autenticação necessária.")
    settings = get_settings()
    try:
        user_id = decode_access_token(credentials.credentials, settings.resolved_secret_key)
        user = db.get(User, uuid.UUID(user_id))
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    if user is None:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    return user


def get_owned_project(project_id: uuid.UUID, user: User, db: Session) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Projeto não encontrado.")
    return project


def get_owned_domain(domain_id: uuid.UUID, user: User, db: Session) -> Domain:
    domain = db.get(Domain, domain_id)
    if domain is None or domain.project.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Domínio não encontrado.")
    return domain


def get_owned_property(property_id: uuid.UUID, user: User, db: Session) -> SearchConsoleProperty:
    prop = db.get(SearchConsoleProperty, property_id)
    if prop is None or prop.connection.user_id != user.id:
        raise HTTPException(status_code=404, detail="Propriedade não encontrada.")
    return prop
