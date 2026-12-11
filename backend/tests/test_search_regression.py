"""Regression test for FTS search surviving the full migration chain.

Migration 0002's batch_alter_table on the `transcripts` table drops triggers
bound to it. Without explicit trigger re-creation in 0002, this silently
breaks search on fresh DBs and all existing user DBs on upgrade.
"""


def test_fts_search_works_after_full_migration_chain(tmp_db):
    """After upgrade to head (which includes 0002's batch_alter_table), the
    FTS triggers must still fire on new inserts so search returns results."""
    tid = tmp_db.create_transcript(url="https://example.com/vid")
    tmp_db.set_transcript_text(
        tid, text="the quick brown fox jumps over the lazy dog",
        segments=[], duration=1.0,
    )
    # Search must return the transcript.
    results = tmp_db.search_transcripts("brown")
    assert len(results) == 1, (
        f"FTS search returned {len(results)} results — expected 1. "
        "This means the FTS triggers got dropped by a migration."
    )
    assert results[0]["id"] == tid


def test_fts_search_reflects_updates(tmp_db):
    """Updates to transcript text must reflect in FTS search results."""
    tid = tmp_db.create_transcript(url="https://example.com/vid")
    tmp_db.set_transcript_text(tid, text="initial content", segments=[], duration=1.0)
    assert len(tmp_db.search_transcripts("initial")) == 1
    # Update text via set_text_only
    tmp_db.set_text_only(tid, "completely different wording now")
    # New search hits the new text
    assert len(tmp_db.search_transcripts("different")) == 1
    # Old text no longer matches
    assert len(tmp_db.search_transcripts("initial")) == 0


def test_fts_search_reflects_deletes(tmp_db):
    """Deleted transcripts must disappear from FTS."""
    tid = tmp_db.create_transcript(url="https://example.com/vid")
    tmp_db.set_transcript_text(tid, text="findme banana", segments=[], duration=1.0)
    assert len(tmp_db.search_transcripts("findme")) == 1
    tmp_db.delete_transcript(tid)
    assert len(tmp_db.search_transcripts("findme")) == 0
