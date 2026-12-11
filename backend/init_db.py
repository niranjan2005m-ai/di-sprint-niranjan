"""Database schema creation and Row Level Security (RLS) setup script."""

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app import models  # noqa: F401 - ensures all models are registered on Base.metadata
from app.database import Base, get_engine

TABLE_NAMES = (
    "households",
    "users",
    "deliveries",
    "messages",
    "pause_periods",
    "delivery_corrections",
)


def init_database(target_engine: Engine | None = None) -> None:
    """Create all tables and enable PostgreSQL RLS with zero policies."""
    engine = target_engine or get_engine()
    Base.metadata.create_all(bind=engine)

    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            for table_name in TABLE_NAMES:
                conn.execute(text(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY;'))


if __name__ == "__main__":
    init_database()
    print("Database tables initialized and RLS enabled (if PostgreSQL).")
