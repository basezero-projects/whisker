"""Segments live in their own table after 0003."""
from sqlalchemy import inspect


def test_segments_table_exists(tmp_db):
    from backend import database
    insp = inspect(database.engine)
    assert "segments" in insp.get_table_names()


def test_set_transcript_text_writes_segments_row(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="T")
    segs = [
        {"start": 0.0, "end": 1.0, "text": "hello"},
        {"start": 1.0, "end": 2.5, "text": "world"},
    ]
    tmp_db.set_transcript_text(tid, text="hello world", segments=segs, duration=2.5)

    from backend import database
    from sqlalchemy import text as sa_text
    with database.SessionLocal() as s:
        rows = s.execute(
            sa_text("SELECT start_ms, end_ms, text FROM segments WHERE transcript_id=:t ORDER BY start_ms"),
            {"t": tid},
        ).all()
    assert [(r.start_ms, r.end_ms, r.text) for r in rows] == [
        (0, 1000, "hello"),
        (1000, 2500, "world"),
    ]


def test_get_transcript_returns_segments_in_legacy_shape(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="T")
    tmp_db.set_transcript_text(
        tid,
        text="hi",
        segments=[{"start": 0.0, "end": 1.0, "text": "hi"}],
        duration=1.0,
    )
    row = tmp_db.get_transcript(tid)
    assert row["segments"] == [{"start": 0.0, "end": 1.0, "text": "hi"}]
