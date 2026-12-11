"""database.py: engine + session factory."""
from sqlalchemy import text
from sqlalchemy.engine import make_url


def test_engine_uses_database_url(tmp_db_url):
    from backend import database
    assert database.engine.url == make_url(tmp_db_url)


def test_session_executes_queries(tmp_db_url):
    from backend import database
    with database.SessionLocal() as session:
        result = session.execute(text("SELECT 1")).scalar()
        assert result == 1


def test_session_commits_on_context_exit(tmp_db_url):
    from backend import database
    with database.SessionLocal() as session:
        session.execute(text("CREATE TABLE x (id INTEGER)"))
        session.execute(text("INSERT INTO x (id) VALUES (1)"))
        session.commit()
    with database.SessionLocal() as session:
        result = session.execute(text("SELECT id FROM x")).scalar()
        assert result == 1
