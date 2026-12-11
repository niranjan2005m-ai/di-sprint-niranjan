"""Shared pytest fixtures using an in-memory SQLite database."""

import os
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Provide a strong deterministic JWT secret for test runs; startup tests override this explicitly.
os.environ["JWT_SECRET_KEY"] = "test-suite-strong-jwt-secret-key-at-least-32-chars"

from app import models  # noqa: E402, F401
from app.config import get_settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai_pause import reset_ai_rate_limits  # noqa: E402
from seed import seed_demo_data  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_settings_cache(monkeypatch):
    """Ensure every test gets a clean Settings cache and valid default test JWT secret."""
    monkeypatch.setenv("JWT_SECRET_KEY", "test-suite-strong-jwt-secret-key-at-least-32-chars")
    get_settings.cache_clear()
    reset_ai_rate_limits()
    yield
    get_settings.cache_clear()
    reset_ai_rate_limits()


@pytest.fixture()
def db_session() -> Session:
    """Provide a clean in-memory SQLite session with foreign keys enabled."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session: Session):
    """Provide a FastAPI TestClient wired to the in-memory SQLite session."""

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def seeded_db(db_session: Session) -> Session:
    """Seed the in-memory DB with demo households, users, pauses, and Nov/Dec deliveries."""
    seed_demo_data(db_session, today_ist=date(2026, 12, 11))
    return db_session
