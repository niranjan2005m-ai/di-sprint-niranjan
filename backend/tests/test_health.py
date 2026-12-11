"""Health endpoint tests."""

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app
from app.routers.health import get_optional_db


def test_health_endpoint_ok(db_session):
    def _override():
        yield db_session

    app.dependency_overrides[get_optional_db] = _override
    try:
        client = TestClient(app)
        response = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "backend": "connected",
        "database": "connected",
        "detail": None,
    }


def test_health_endpoint_when_database_not_configured():
    def _override():
        yield None

    app.dependency_overrides[get_optional_db] = _override
    try:
        client = TestClient(app)
        response = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "degraded"
    assert data["backend"] == "connected"
    assert data["database"] == "unavailable"


def test_health_endpoint_hides_database_secrets_on_failure():
    class FailingSession:
        def execute(self, _stmt):
            raise OperationalError(
                "SELECT 1",
                {},
                Exception("password authentication failed for SUPER_SECRET_PASSWORD"),
            )

    def _override():
        yield FailingSession()

    app.dependency_overrides[get_optional_db] = _override
    try:
        client = TestClient(app)
        response = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert "SUPER_SECRET_PASSWORD" not in response.text
    assert response.json()["database"] == "unavailable"
