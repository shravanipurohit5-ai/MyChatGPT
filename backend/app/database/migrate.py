"""Idempotent, additive migration for existing databases.

Run from the project root:
    python -m backend.app.database.migrate

What it does (and only this):
- Creates missing tables (user_settings, uploaded_files) via create_all.
- Adds missing columns on `messages` (provider, model, sources,
  tool_activity) and missing owner/parent indexes if absent.
- Converts conversations.user_id to NOT NULL ONLY when zero owner-less
  rows exist (checked live before the ALTER); otherwise it skips and
  reports how many rows need attention. It never deletes or rewrites rows.

Safe to run repeatedly. Existing user data is untouched.
"""

from sqlalchemy import inspect, text


def _column_names(inspector, table):
    return {col["name"] for col in inspector.get_columns(table)}


def _index_columns(inspector, table):
    indexed = set()
    for idx in inspector.get_indexes(table):
        for col in idx.get("column_names") or []:
            indexed.add(col)
    return indexed


def migrate(engine) -> list[str]:
    from backend.app.database.connection import Base
    from backend.app.database import models  # noqa: F401  (registers tables)

    notes = []

    # 1. New tables only; create_all is a no-op for tables that exist.
    Base.metadata.create_all(bind=engine)
    notes.append("tables ensured (user_settings/uploaded_files created if missing)")

    inspector = inspect(engine)
    dialect = engine.dialect.name

    with engine.begin() as conn:
        # 2. Additive columns on messages.
        if "messages" in inspector.get_table_names():
            existing = _column_names(inspector, "messages")
            additions = {
                "provider": "VARCHAR(50)",
                "model": "VARCHAR(100)",
                "sources": "JSON",
                "tool_activity": "JSON",
            }
            for name, ddl_type in additions.items():
                if name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE messages ADD COLUMN {name} {ddl_type}")
                    )
                    notes.append(f"messages.{name} added")
                else:
                    notes.append(f"messages.{name} already present")

        # 3. Helpful indexes (create_all does not add these to old tables).
        inspector = inspect(engine)
        wanted_indexes = [
            ("conversations", "user_id", "ix_conversations_user_id"),
            ("messages", "conversation_id", "ix_messages_conversation_id"),
        ]
        for table, column, index_name in wanted_indexes:
            if table not in inspector.get_table_names():
                continue
            if column not in _index_columns(inspector, table):
                conn.execute(
                    text(
                        f"CREATE INDEX {index_name} ON {table} ({column})"
                    )
                )
                notes.append(f"index {index_name} added on {table}.{column}")
            else:
                notes.append(f"{table}.{column} already indexed")

        # 4. NOT NULL on conversations.user_id - only with zero null rows.
        if dialect == "mysql" and "conversations" in inspector.get_table_names():
            null_count = conn.execute(
                text("SELECT COUNT(*) FROM conversations WHERE user_id IS NULL")
            ).scalar()
            if null_count == 0:
                conn.execute(
                    text(
                        "ALTER TABLE conversations "
                        "MODIFY user_id INTEGER NOT NULL"
                    )
                )
                notes.append(
                    "conversations.user_id set NOT NULL (0 owner-less rows)"
                )
            else:
                notes.append(
                    f"SKIPPED user_id NOT NULL: {null_count} owner-less "
                    "conversation(s) exist; assign or remove them first"
                )
        elif dialect == "sqlite":
            notes.append(
                "sqlite: user_id NOT NULL enforced for new databases only "
                "(existing tables are not rebuilt)"
            )

    return notes


if __name__ == "__main__":
    from backend.app.database.connection import engine

    for note in migrate(engine):
        print(f"- {note}")
    print("Migration complete. No rows were deleted or rewritten.")
