"""models.py — SQLAlchemy ORM models mirror today's schema 1:1 (pre-migration)."""
from sqlalchemy import inspect


def test_base_registers_expected_tables(tmp_db_url):
    from backend.models import Base
    table_names = set(Base.metadata.tables.keys())
    assert table_names == {
        "orgs",
        "transcripts",
        "claude_requests",
        "tags",
        "transcript_tags",
        "tag_rules",
        "segments",
        "jobs",
        "studio_sessions",
        "studio_turns",
        "studio_notes",
    }


def test_transcripts_has_expected_columns(tmp_db_url):
    from backend.models import Transcript
    cols = {c.name for c in inspect(Transcript).columns}
    assert cols == {
        "id", "org_id", "url", "title", "status", "phase", "text", "segments",
        "duration", "structure", "error", "blob_key", "source_path", "progress",
        "created_at", "updated_at",
    }


def test_create_all_produces_working_schema(tmp_db_url):
    from backend import database
    from backend.models import Base, Org, Transcript
    Base.metadata.create_all(database.engine)
    with database.SessionLocal() as s:
        org = Org(slug="local")
        s.add(org)
        s.commit()
        t = Transcript(url="https://example.com", title="Hi", org_id=org.id)
        s.add(t)
        s.commit()
        assert t.id is not None
        assert t.status == "pending"
