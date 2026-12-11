"""Tests for the backend/search/ interface + dispatcher."""
import pytest

from backend.search import open_search
from backend.search.sqlite_fts import SQLiteFtsSearch


def test_open_search_returns_sqlite_driver_for_sqlite_url():
    drv = open_search("sqlite:///:memory:")
    assert isinstance(drv, SQLiteFtsSearch)


def test_open_search_returns_pg_driver_for_postgres_url():
    from backend.search.pg_fts import PostgresFtsSearch
    drv = open_search("postgresql://u:p@h/d")
    assert isinstance(drv, PostgresFtsSearch)


def test_open_search_raises_for_unknown_url():
    with pytest.raises(ValueError, match="unknown database URL scheme"):
        open_search("mongodb://nope")


def test_sqlite_search_returns_same_shape_as_db_search(tmp_db):
    tid = tmp_db.create_transcript(url="https://example.com/a")
    tmp_db.set_title(tid, "Python on rocket engines")
    tmp_db.set_transcript_text(tid, text="rocket fuel composition", segments=[], duration=1.0)

    from backend import database

    drv = open_search("sqlite:///")
    with database.SessionLocal() as s:
        results = drv.search(s, "rocket", limit=40)

    assert len(results) == 1
    r = results[0]
    assert set(r.keys()) >= {
        "id", "url", "title", "status", "phase", "duration",
        "created_at", "snippet", "tags",
    }
    assert r["id"] == tid
    assert "<mark>" in r["snippet"]


def test_pg_search_raises_not_implemented():
    from backend.search.pg_fts import PostgresFtsSearch
    drv = PostgresFtsSearch()
    with pytest.raises(NotImplementedError, match="Postgres FTS lands in Phase 2"):
        drv.search(None, "anything", limit=40)
