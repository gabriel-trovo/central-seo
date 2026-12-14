import os

from cryptography.fernet import Fernet

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["TESTING"] = "true"
os.environ["GOOGLE_CLIENT_ID"] = "test-client"
os.environ["GOOGLE_CLIENT_SECRET"] = "test-secret"
os.environ["GOOGLE_REDIRECT_URI"] = "http://localhost:8000/api/integrations/google/callback"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
os.environ["SYNC_INLINE"] = "true"
os.environ["AUTO_CREATE_SCHEMA"] = "true"

from app.config import get_settings

get_settings.cache_clear()

from app.database import Base, SessionLocal, engine
from app.main import app

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def session(database):
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(database):
    with TestClient(app) as test_client:
        yield test_client
