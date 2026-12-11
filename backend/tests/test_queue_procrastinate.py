"""Tests for backend/jobqueue/procrastinate.py.

Skipped unless POSTGRES is reachable. Set WHISKER_TEST_POSTGRES_URL to enable:
  postgresql+psycopg://whisker:whisker@127.0.0.1:5432/whisker_test

docker-compose.yml provides a ready Postgres on 5432.
"""
import os
import importlib
import pytest


_pg_url = os.environ.get("WHISKER_TEST_POSTGRES_URL") or None

requires_pg = pytest.mark.skipif(
    not _pg_url,
    reason="WHISKER_TEST_POSTGRES_URL not set - run docker compose up postgres first",
)


def _bootstrap_pg(monkeypatch):
    """Reload config/database/db/procrastinate against the test Postgres URL,
    run migrations, and clear leftover queue state from previous tests so each
    test sees an empty jobs table.

    Important: procrastinate.py caches `SessionLocal` at module import time,
    so we MUST reload it AFTER reloading database — otherwise enqueue/_finish
    write through a stale engine bound to whichever URL the first test set.
    Stale handler dict (`_handlers`) and global worker task state are also
    reset for free by the reload.
    """
    monkeypatch.setenv("DATABASE_URL", _pg_url)
    from backend import config, database
    importlib.reload(config)
    importlib.reload(database)

    from backend import db as db_mod
    importlib.reload(db_mod)
    db_mod.init_schema()

    import backend.jobqueue.procrastinate as proc_mod
    importlib.reload(proc_mod)

    # Drain any rows left over from previous tests in the suite. We cannot
    # truncate `orgs` (migrations seed the singleton local org once and
    # `_local_org_id` would then 500), so just wipe the queue.
    from sqlalchemy import text
    with database.SessionLocal() as s:
        s.execute(text("DELETE FROM jobs"))
        s.commit()

    return proc_mod


@requires_pg
def test_enqueue_and_get_job_roundtrip(monkeypatch):
    """After enqueue, get_job returns the same payload with status='queued'."""
    proc = _bootstrap_pg(monkeypatch)

    jid = proc.enqueue("test.type", {"hello": "world"})
    got = proc.get_job(jid)
    assert got is not None
    assert got["type"] == "test.type"
    assert got["payload"] == {"hello": "world"}
    assert got["status"] == "queued"


@requires_pg
def test_run_worker_once_runs_handler(monkeypatch):
    """Worker picks the job up, the handler executes, and the row is done."""
    proc = _bootstrap_pg(monkeypatch)

    calls: list[dict] = []

    def handler(payload):
        calls.append(payload)
        return {"ok": True}

    proc.register_handler("test.handled", handler)
    jid = proc.enqueue("test.handled", {"n": 7})

    import asyncio
    assert asyncio.run(proc.run_worker_once()) is True
    assert calls == [{"n": 7}]

    final = proc.get_job(jid)
    assert final["status"] == "done"
    assert final["result"] == {"ok": True}
