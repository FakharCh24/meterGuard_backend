from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(settings.database_url, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_schema() -> None:
    """Create missing tables, and add columns introduced after a database was made.

    ``create_all`` never changes an existing table, so databases created before
    ``anomaly_flags.resolved_at`` existed need the column added here.
    """
    Base.metadata.create_all(bind=engine)
    column = Base.metadata.tables["anomaly_flags"].c.resolved_at
    existing = {c["name"] for c in inspect(engine).get_columns("anomaly_flags")}
    if column.name not in existing:
        column_type = column.type.compile(dialect=engine.dialect)
        with engine.begin() as connection:
            connection.execute(
                text(f"ALTER TABLE anomaly_flags ADD COLUMN {column.name} {column_type}")
            )


# Ids are 32-bit integers in PostgreSQL; a larger number makes the query fail.
_MAX_ID = 2**31 - 1


def get_by_id(db, model, object_id: int):
    """Like ``db.get``, but an id too large to exist is simply not found."""
    if not 0 < object_id <= _MAX_ID:
        return None
    return db.get(model, object_id)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
