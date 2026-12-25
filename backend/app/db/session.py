from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

# SQLite connection requirements check_same_thread for multi-thread requests
connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args
)

if settings.DATABASE_URL.startswith("sqlite"):
    # SQLite ignores foreign keys unless asked per connection, so every
    # ondelete="CASCADE" in the models is silently a no-op locally — deleting
    # a user leaves their marks and grading-scale rows behind. Postgres
    # enforces them already.
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
elif engine.dialect.driver == "psycopg2":
    # Supabase's id columns are uuid, but the models and API use text ids.
    # Without this the driver returns UUID objects and responses fail.
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _read_uuids_as_text(dbapi_connection, _record):
        from psycopg2 import extensions
        uuid_as_text = extensions.new_type((2950,), "UUID_AS_TEXT", lambda value, _cursor: value)
        extensions.register_type(uuid_as_text, dbapi_connection)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
TestingSessionLocal = SessionLocal

Base = declarative_base()

def ensure_schema():
    """
    Adds columns that `Base.metadata.create_all()` cannot.

    create_all only creates MISSING TABLES — it never alters an existing one.
    So on any database that already has `marks`, a newly added column is simply
    absent and every query against that model fails with "column does not
    exist". This project has no migration tool (no Alembic, no SQL migrations),
    so the additive columns are applied here.

    Idempotent: each column is checked against the live schema first, so this
    is a no-op on an already-migrated database and on a fresh one that
    create_all just built correctly.

    ponytail: a hand-rolled additive migration, and it only handles ADD COLUMN.
    Anything needing a backfill, a type change, or a drop wants a real
    migration tool — adopt Alembic at that point rather than growing this.
    """
    from sqlalchemy import inspect, text

    # (table, column, DDL type) — additive only.
    required_columns = [
        ("marks", "retake_of_mark_id", "VARCHAR"),
        ("users", "email_reminders", "BOOLEAN DEFAULT FALSE NOT NULL"),
        ("notifications", "emailed_at", "TIMESTAMP WITH TIME ZONE"),
        ("planned_courses", "parts", "JSON DEFAULT '[]' NOT NULL"),
    ]

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    for table, column, coltype in required_columns:
        if table not in existing_tables:
            continue  # create_all will build it with the column already there
        if column in {c["name"] for c in inspector.get_columns(table)}:
            continue
        with engine.begin() as conn:
            conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {coltype}'))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
