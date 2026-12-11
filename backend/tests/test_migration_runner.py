"""Migration runner — new DB gets upgraded from scratch; existing DB gets stamped."""
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, inspect


def test_run_migrations_on_empty_db(tmp_path, monkeypatch):
    db_file = tmp_path / "empty.db"
    url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)

    import importlib
    from backend import config, database
    importlib.reload(config)
    importlib.reload(database)

    database.run_migrations()

    insp = inspect(create_engine(url))
    assert "transcripts" in insp.get_table_names()
    assert "alembic_version" in insp.get_table_names()


def test_run_migrations_stamps_pre_existing_db(tmp_path, monkeypatch):
    """DBs created by the old raw-sqlite3 init_schema have no alembic_version.
    Runner detects 'transcripts exists, alembic_version missing' and stamps."""
    db_file = tmp_path / "legacy.db"
    # Simulate a pre-Phase-0 database by creating the transcripts table raw.
    conn = sqlite3.connect(db_file)
    conn.execute("""
        CREATE TABLE transcripts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL,
            title TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            phase TEXT,
            text TEXT,
            segments TEXT,
            duration REAL,
            structure TEXT,
            error TEXT,
            audio_path TEXT,
            progress REAL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Pre-Phase-0 init_schema created all these tables — include them so the
    # 0002 migration (which ALTERs every data table) has something to ALTER.
    conn.execute("""
        CREATE TABLE tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE tag_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            keyword TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE claude_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transcript_id INTEGER NOT NULL,
            model TEXT NOT NULL,
            instruction TEXT NOT NULL,
            response_text TEXT NOT NULL,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            cache_creation_input_tokens INTEGER NOT NULL DEFAULT 0,
            cache_read_input_tokens INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Pre-Phase-0 init_schema also created the FTS virtual table + triggers;
    # include them so later migrations that rebuild the FTS index have a
    # target table to rebuild.
    conn.execute("""
        CREATE VIRTUAL TABLE transcripts_fts USING fts5(
            title, text,
            content='transcripts',
            content_rowid='id',
            tokenize='unicode61 remove_diacritics 2'
        )
    """)
    conn.commit()
    conn.close()

    url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    import importlib
    from backend import config, database
    importlib.reload(config)
    importlib.reload(database)

    database.run_migrations()

    conn = sqlite3.connect(db_file)
    row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    conn.close()
    # Runner stamps legacy DBs at 0001, then upgrades to the current head.
    # includes 0002 (orgs), 0003 (segments), 0004 (jobs), 0005 (blob_key rename),
    # 0006 (source_path), 0007 (FTS rebuild), and 0008 (Studio sessions).
    assert row == ("0008",)
