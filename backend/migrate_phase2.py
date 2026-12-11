"""Idempotent Phase 2 schema migration adding messages.delivery_date safely."""

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.database import get_engine


def migrate_phase2(target_engine: Engine | None = None) -> None:
    """Safely add messages.delivery_date and its index without altering existing rows."""
    engine = target_engine or get_engine()

    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS delivery_date DATE NULL;"))
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_messages_delivery_date "
                    "ON messages (delivery_date);"
                )
            )
    elif engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            columns = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(messages);")).fetchall()
            }
            if "delivery_date" not in columns:
                conn.execute(text("ALTER TABLE messages ADD COLUMN delivery_date DATE NULL;"))
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_messages_delivery_date "
                    "ON messages (delivery_date);"
                )
            )


if __name__ == "__main__":
    migrate_phase2()
    print("Phase 2 migration applied safely.")
