"""SQLAlchemy engine and request-scoped sessions."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from workflow_management.config import settings


class Base(DeclarativeBase):
    """Base class for workflow-management database models."""


def build_engine(database_url: str) -> Engine:
    """Build a database engine and prepare the local SQLite directory."""
    connect_args: dict[str, object] = {}
    if database_url.startswith("sqlite:"):
        connect_args["check_same_thread"] = False
        if database_url != "sqlite:///:memory:":
            path = database_url.removeprefix("sqlite:///")
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(database_url, connect_args=connect_args)


engine = build_engine(settings.database_url)
SessionFactory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session() -> Generator[Session, None, None]:
    """Yield one SQLAlchemy session per request."""
    with SessionFactory() as session:
        yield session

