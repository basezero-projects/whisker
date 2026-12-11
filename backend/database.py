"""SQLAlchemy engine + session factory.

Reads DATABASE_URL from backend.config. SQLite gets WAL journal mode enabled
so the MCP server can read concurrently while the API writes (same guarantee
the old raw-sqlite3 code provided).
"""
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

from backend import config


def _make_engine():
    eng = create_engine(
        config.DATABASE_URL,
        # check_same_thread=False is required for SQLite when Session lifespan
        # spans async task boundaries (our FastAPI routes do).
        connect_args={"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {},
        future=True,
    )
    if config.DATABASE_URL.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return eng


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


_BACKEND_DIR = Path(__file__).resolve().parent


def _alembic_config() -> AlembicConfig:
    cfg = AlembicConfig(str(_BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", config.DATABASE_URL.replace("%", "%%"))
    return cfg


def run_migrations() -> None:
    """Idempotent migration runner.

    - Fresh DB: runs every migration from scratch.
    - Pre-Phase-0 DB (transcripts table exists, alembic_version missing):
      stamp at 0001 first, then run any newer migrations.
    - Already-migrated DB: no-op upgrade.
    """
    cfg = _alembic_config()
    insp = inspect(engine)
    table_names = set(insp.get_table_names())

    if "transcripts" in table_names and "alembic_version" not in table_names:
        # Legacy database created by the old init_schema — adopt it.
        command.stamp(cfg, "0001")

    command.upgrade(cfg, "head")
