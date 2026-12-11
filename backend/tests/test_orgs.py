"""orgs table + org_id on all tables."""
from sqlalchemy import inspect, text


def test_orgs_table_exists(tmp_db):
    from backend import database
    insp = inspect(database.engine)
    assert "orgs" in insp.get_table_names()


def test_local_org_row_auto_created(tmp_db):
    from backend import database
    with database.SessionLocal() as s:
        rows = s.execute(text("SELECT id, slug FROM orgs")).all()
        assert len(rows) == 1
        assert rows[0].slug == "local"


def test_every_data_table_has_org_id(tmp_db):
    from backend import database
    insp = inspect(database.engine)
    for table in ("transcripts", "tags", "tag_rules", "claude_requests"):
        cols = {c["name"] for c in insp.get_columns(table)}
        assert "org_id" in cols, f"{table} missing org_id"


def test_create_transcript_assigns_local_org(tmp_db):
    tid = tmp_db.create_transcript(url="u")
    from backend import database
    with database.SessionLocal() as s:
        row = s.execute(text("SELECT org_id FROM transcripts WHERE id=:i"), {"i": tid}).one()
        assert row.org_id is not None
