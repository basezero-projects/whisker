"""Tests for backend/fts.py — transcripts_fts trigger helper."""
from sqlalchemy import text

from backend.fts import ensure_transcripts_fts


def test_ensure_creates_fts_table_and_triggers_from_scratch(tmp_db):
    """Drop everything FTS and re-create via the helper."""
    from backend import database

    with database.engine.connect() as c:
        c.execute(text("DROP TRIGGER IF EXISTS transcripts_au"))
        c.execute(text("DROP TRIGGER IF EXISTS transcripts_ad"))
        c.execute(text("DROP TRIGGER IF EXISTS transcripts_ai"))
        c.execute(text("DROP TABLE IF EXISTS transcripts_fts"))
        c.commit()

    ensure_transcripts_fts(database.engine)

    # FTS table exists with the right tokenizer.
    with database.engine.connect() as c:
        row = c.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type='table' AND name='transcripts_fts'"
            )
        ).first()
    assert row is not None
    assert "unicode61" in row[0]

    # All three triggers present.
    with database.engine.connect() as c:
        names = {
            r[0]
            for r in c.execute(
                text(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='trigger' AND name LIKE 'transcripts_%'"
                )
            )
        }
    assert {"transcripts_ai", "transcripts_ad", "transcripts_au"}.issubset(names)


def test_ensure_is_idempotent(tmp_db):
    """Calling twice must not error — migrations run sequentially."""
    from backend import database

    ensure_transcripts_fts(database.engine)
    ensure_transcripts_fts(database.engine)  # must not raise


def test_ensure_rebuilds_index_from_existing_rows(tmp_db):
    """After a transcripts-table rewrite the FTS index must be re-populated
    from the current rows so search works immediately.
    """
    from backend import database

    tid = tmp_db.create_transcript(url="https://example.com/a")
    tmp_db.set_title(tid, "Rebuildable title")
    tmp_db.set_transcript_text(tid, text="searchable body content", segments=[], duration=1.0)

    with database.engine.connect() as c:
        c.execute(text("DROP TRIGGER IF EXISTS transcripts_au"))
        c.execute(text("DROP TRIGGER IF EXISTS transcripts_ad"))
        c.execute(text("DROP TRIGGER IF EXISTS transcripts_ai"))
        c.execute(text("DROP TABLE IF EXISTS transcripts_fts"))
        c.commit()

    ensure_transcripts_fts(database.engine)

    results = tmp_db.search_transcripts("rebuildable")
    assert len(results) == 1
    assert results[0]["id"] == tid
