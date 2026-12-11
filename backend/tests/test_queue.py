"""Queue interface + in-proc driver."""
import asyncio
import time

import pytest


def test_enqueue_returns_id_and_persists(tmp_db):
    from backend.jobqueue import enqueue, get_job
    jid = enqueue("transcribe", {"url": "https://x"})
    assert isinstance(jid, int)
    job = get_job(jid)
    assert job["type"] == "transcribe"
    assert job["payload"] == {"url": "https://x"}
    assert job["status"] == "queued"


@pytest.mark.asyncio
async def test_inproc_worker_runs_handler(tmp_db):
    from backend.jobqueue import enqueue, get_job, register_handler, run_worker_once

    calls = []

    def handler(payload):
        calls.append(payload)
        return {"ok": True}

    register_handler("test.echo", handler)
    jid = enqueue("test.echo", {"msg": "hi"})
    await run_worker_once()
    job = get_job(jid)
    assert job["status"] == "done"
    assert job["result"] == {"ok": True}
    assert calls == [{"msg": "hi"}]


@pytest.mark.asyncio
async def test_inproc_worker_does_not_block_event_loop(tmp_db):
    """Blocking handlers must not starve FastAPI's event loop."""
    from backend.jobqueue import enqueue, get_job, register_handler, run_worker_once

    def handler(_payload):
        time.sleep(0.25)
        return {"ok": True}

    register_handler("test.blocking", handler)
    jid = enqueue("test.blocking", {})

    started = time.perf_counter()
    task = asyncio.create_task(run_worker_once())
    await asyncio.sleep(0.05)

    assert time.perf_counter() - started < 0.15
    assert await task is True
    assert get_job(jid)["status"] == "done"


@pytest.mark.asyncio
async def test_inproc_worker_records_errors(tmp_db):
    """Handler that raises eventually marks the job as error after MAX_ATTEMPTS."""
    from backend.jobqueue import enqueue, get_job, register_handler, run_worker_once
    from backend.jobqueue.inproc import MAX_ATTEMPTS

    def boom(_):
        raise RuntimeError("kaboom")

    register_handler("test.boom", boom)
    jid = enqueue("test.boom", {})
    # Run until the job terminates (done or error).
    for _ in range(MAX_ATTEMPTS + 2):
        ran = await run_worker_once()
        if not ran:
            break
        if get_job(jid)["status"] in ("done", "error"):
            break
    job = get_job(jid)
    assert job["status"] == "error"
    assert "kaboom" in job["error"]


@pytest.mark.asyncio
async def test_inproc_worker_retries_on_failure(tmp_db):
    """Handlers that raise are retried up to MAX_ATTEMPTS times."""
    from backend.jobqueue import enqueue, get_job, register_handler, run_worker_once

    attempts_seen = []

    def flaky(payload):
        attempts_seen.append(len(attempts_seen) + 1)
        raise RuntimeError(f"attempt {len(attempts_seen)}")

    register_handler("test.flaky", flaky)
    jid = enqueue("test.flaky", {})

    # Run until the job terminates (done or error).
    for _ in range(10):
        ran = await run_worker_once()
        if not ran:
            break
        job = get_job(jid)
        if job["status"] in ("done", "error"):
            break

    job = get_job(jid)
    assert job["status"] == "error"  # Failed all retries
    assert len(attempts_seen) == 3  # MAX_ATTEMPTS


@pytest.mark.asyncio
async def test_inproc_worker_start_fails_jobs_a_crash_left_running(tmp_db):
    from backend.jobqueue import enqueue, get_job, has_live_job, start_worker, stop_worker
    from backend.jobqueue.inproc import _claim_next_queued

    stale = enqueue("test.stale", {"transcript_id": 7})
    _claim_next_queued()  # running when the engine was killed
    waiting = enqueue("test.waiting", {"transcript_id": 8})
    assert has_live_job(7) and has_live_job(8)

    start_worker()
    try:
        # Checked before the worker task gets a turn, so only the start itself acted.
        assert get_job(stale)["status"] == "error"
        assert get_job(stale)["error"].startswith("Interrupted")
        assert get_job(waiting)["status"] == "queued"
        assert not has_live_job(7) and has_live_job(8)
    finally:
        await stop_worker()


def test_has_live_job_ignores_finished_jobs(tmp_db):
    from backend.jobqueue import enqueue, has_live_job
    from backend.jobqueue.inproc import _claim_next_queued, _finish

    for status in ("done", "error"):
        jid = enqueue("test.finished", {"transcript_id": 5})
        _claim_next_queued()
        _finish(jid, status=status)
    assert not has_live_job(5)
