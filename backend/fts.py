"""SQLite FTS5 index + trigger management for the `transcripts` table.

Every Alembic migration that uses `batch_alter_table("transcripts")` on SQLite
drops these triggers as a side effect — SQLAlchemy's batch mode copies the
table to a temp name and re-creates it without the triggers. Each such
migration MUST call `ensure_transcripts_fts()` at the end of `upgrade()` to
put them back.
"""
from typing import Union

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine


_FTS_TABLE_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS transcripts_fts USING fts5(
    title, text,
    content='transcripts',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
)
"""

_TRIGGER_AI = """
CREATE TRIGGER IF NOT EXISTS transcripts_ai AFTER INSERT ON transcripts BEGIN
    INSERT INTO transcripts_fts(rowid, title, text)
    VALUES (new.id, COALESCE(new.title, ''), COALESCE(new.text, ''));
END
"""

_TRIGGER_AD = """
CREATE TRIGGER IF NOT EXISTS transcripts_ad AFTER DELETE ON transcripts BEGIN
    INSERT INTO transcripts_fts(transcripts_fts, rowid, title, text)
    VALUES('delete', old.id, COALESCE(old.title, ''), COALESCE(old.text, ''));
END
"""

_TRIGGER_AU = """
CREATE TRIGGER IF NOT EXISTS transcripts_au AFTER UPDATE ON transcripts BEGIN
    INSERT INTO transcripts_fts(transcripts_fts, rowid, title, text)
    VALUES('delete', old.id, COALESCE(old.title, ''), COALESCE(old.text, ''));
    INSERT INTO transcripts_fts(rowid, title, text)
    VALUES (new.id, COALESCE(new.title, ''), COALESCE(new.text, ''));
END
"""


def _run_ensure(conn: Connection) -> None:
    conn.execute(text(_FTS_TABLE_SQL))
    conn.execute(text(_TRIGGER_AI))
    conn.execute(text(_TRIGGER_AD))
    conn.execute(text(_TRIGGER_AU))
    # Rebuild populates the FTS index from `transcripts` rows — important
    # after any table rewrite that cleared the virtual table's shadow rows.
    conn.execute(text("INSERT INTO transcripts_fts(transcripts_fts) VALUES('rebuild')"))


def ensure_transcripts_fts(bind: Union[Engine, Connection]) -> None:
    """Idempotently create the transcripts_fts virtual table + its three
    triggers, then rebuild the index from the current `transcripts` rows.

    Accepts either an Engine (opens its own transaction) or a live Connection
    (reuses it — required when called from inside an Alembic migration where
    a separate engine.begin() would deadlock against the migration's open
    transaction).

    Safe to call on a Postgres bind too — it's a no-op (tsvector-based search
    lives in backend/search/pg_fts.py).
    """
    dialect = bind.dialect.name
    if dialect != "sqlite":
        return

    if isinstance(bind, Connection):
        _run_ensure(bind)
    else:
        with bind.begin() as conn:
            _run_ensure(conn)
