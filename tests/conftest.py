"""Shared isolated API fixtures."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from workflow_management.config import settings
from workflow_management.database import Base, get_session
from workflow_management.main import app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    """Provide an in-memory database and internal service credentials."""
    monkeypatch.setattr(settings, "workflow_service_token", SecretStr("test-service-token-is-longer-than-thirty-two-characters"))
    database_engine: Engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(database_engine)
    test_sessions = sessionmaker(
        bind=database_engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    def override_session() -> Generator[Session, None, None]:
        with test_sessions() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(database_engine)
    database_engine.dispose()


@pytest.fixture
def service_headers() -> dict[str, str]:
    """Return test-only internal service and tenant headers."""
    return {
        "Authorization": "Bearer test-service-token-is-longer-than-thirty-two-characters",
        "X-Tenant-ID": "tenant-test",
    }

