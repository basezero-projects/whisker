"""In-process SQLite job queue driver with atomic claiming and event-driven wakeups."""
import asyncio
import json
import traceback
from typing import Callable, Optional

from sqlalchemy import select, text, update, func

from backend.database import SessionLocal
from backend.db import _local_org_id
from backend.models import Job


MAX_ATTEMPTS = 3
_RETRY_BACKOFF_SECONDS = 1.5


class NonRetryableError(Exception):
    """Raised by a job handler when retrying cannot succeed (e.g. missing file)."""


_handlers: dict[str, Callable[[dict], dict | None]] = {}
_final_failure_handlers: dict[str, Callable[[dict, str], None]] = {}
_worker_task: Optional[asyncio.Task] = None
_stop_event: Optional[asyncio.Event] = None
_wake_event: Optional[asyncio.Event] = None
_worker_loop_ref: Optional[asyncio.AbstractEventLoop] = None


def register_handler(job_type: str, fn: Callable[[dict], dict | None]) -> None:
    _handlers[job_type] = fn


def register_final_failure_handler(job_type: str, fn: Callable[[dict, str], None]) -> None:
    _final_failure_handlers[job_type] = fn


def _signal_wake() -> None:
    loop = _worker_loop_ref
    ev = _wake_event
    if loop is None or ev is None or loop.is_closed():
        return
    try:
        loop.call_soon_threadsafe(ev.set)
    except RuntimeError:
        pass


def enqueue(job_type: str, payload: dict) -> int:
    with SessionLocal() as s:
        j = Job(
            org_id=_local_org_id(s),
            type=job_type,
            payload=json.dumps(payload),
        )
        s.add(j)
        s.commit()
        jid = j.id
    _signal_wake()
    return jid


def get_job(jid: int) -> Optional[dict]:
    with SessionLocal() as s:
        row = s.get(Job, jid)
        if row is None:
            return None
        return {
            "id": row.id,
            "type": row.type,
            "payload": json.loads(row.payload) if row.payload else {},
            "status": row.status,
            "attempts": row.attempts,
            "result": json.loads(row.result) if row.result else None,
            "error": row.error,
        }


def has_live_job(transcript_id: int) -> bool:
    """Whether a queued or running job still works on this transcript."""
    with SessionLocal() as s:
        payloads = s.execute(
            select(Job.payload).where(Job.status.in_(("queued", "running")))
        ).scalars().all()
    return any(json.loads(p or "{}").get("transcript_id") == transcript_id for p in payloads)


def cancel_queued_for_transcript(transcript_id: int) -> int:
    """Mark any queued jobs for `transcript_id` as cancelled so retries cannot race deletes or manual retries."""
    with SessionLocal() as s:
        rows = s.execute(
            select(Job.id, Job.payload).where(Job.status == "queued")
        ).all()
        ids = [
            row.id
            for row in rows
            if json.loads(row.payload or "{}").get("transcript_id") == transcript_id
        ]
        if not ids:
            return 0
        res = s.execute(
            update(Job)
            .where(Job.id.in_(ids), Job.status == "queued")
            .values(
                status="cancelled",
                error="Cancelled by user action.",
                updated_at=func.current_timestamp(),
            )
        )
        s.commit()
        return res.rowcount or 0


def _fail_interrupted_jobs() -> None:
    # This driver serves a single engine process, so a job still marked running when
    # its worker starts was cut off by a crash or a hard kill, and nothing will finish it.
    with SessionLocal() as s:
        s.execute(
            update(Job).where(Job.status == "running").values(
                status="error",
                error="Interrupted: the engine stopped while this job was running.",
                updated_at=func.current_timestamp(),
            )
        )
        s.commit()


def _claim_next_queued() -> Optional[dict]:
    """Atomically claim one queued row in a single conditional UPDATE ... RETURNING."""
    with SessionLocal() as s:
        row = s.execute(
            text(
                """
                UPDATE jobs
                SET status = 'running',
                    attempts = attempts + 1,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = (
                    SELECT id FROM jobs
                    WHERE status = 'queued'
                    ORDER BY created_at ASC, id ASC
                    LIMIT 1
                )
                AND status = 'queued'
                RETURNING id, type, payload, status, attempts, result, error
                """
            )
        ).mappings().one_or_none()
        s.commit()
        if row is None:
            return None
        return {
            "id": row["id"],
            "type": row["type"],
            "payload": json.loads(row["payload"]) if row["payload"] else {},
            "status": row["status"],
            "attempts": row["attempts"],
            "result": json.loads(row["result"]) if row["result"] else None,
            "error": row["error"],
        }


def _finish(jid: int, *, status: str, result: Optional[dict] = None, error: Optional[str] = None):
    with SessionLocal() as s:
        s.execute(
            update(Job).where(Job.id == jid).values(
                status=status,
                result=json.dumps(result) if result is not None else None,
                error=error,
                updated_at=func.current_timestamp(),
            )
        )
        s.commit()


def _requeue(jid: int, error_so_far: str):
    """Flip a running job back to queued so the worker retries it."""
    with SessionLocal() as s:
        s.execute(
            update(Job).where(Job.id == jid).values(
                status="queued",
                error=error_so_far,
                updated_at=func.current_timestamp(),
            )
        )
        s.commit()


async def run_worker_once() -> bool:
    """Run one step: claim and execute one queued job. Returns True if a job ran."""
    job = await asyncio.to_thread(_claim_next_queued)
    if job is None:
        return False
    handler = _handlers.get(job["type"])
    if handler is None:
        await asyncio.to_thread(
            _finish, job["id"], status="error", error=f"no handler registered for {job['type']}"
        )
        return True
    try:
        result = await asyncio.to_thread(handler, job["payload"])
        await asyncio.to_thread(
            _finish, job["id"], status="done", result=result if isinstance(result, dict) else None
        )
    except Exception as e:
        tb = traceback.format_exc()
        err_msg = f"{type(e).__name__}: {e}\n\n{tb}"[:10_000]
        can_retry = not isinstance(e, NonRetryableError) and job["attempts"] < MAX_ATTEMPTS
        if can_retry:
            await asyncio.to_thread(_requeue, job["id"], err_msg)
            _signal_wake()
        else:
            await asyncio.to_thread(_finish, job["id"], status="error", error=err_msg)
            final_cb = _final_failure_handlers.get(job["type"])
            if final_cb is not None:
                try:
                    await asyncio.to_thread(final_cb, job["payload"], err_msg)
                except Exception:
                    traceback.print_exc()
    return True


async def _worker_loop(stop_event: asyncio.Event, wake_event: asyncio.Event):
    while not stop_event.is_set():
        wake_event.clear()
        ran = await run_worker_once()
        if ran:
            # Brief backoff if the job requeued itself, otherwise check immediately for next queued job.
            if wake_event.is_set():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=_RETRY_BACKOFF_SECONDS)
                except asyncio.TimeoutError:
                    pass
            continue

        # Wait until either enqueue() signals wake_event or stop_event fires.
        stop_task = asyncio.create_task(stop_event.wait())
        wake_task = asyncio.create_task(wake_event.wait())
        try:
            _, pending = await asyncio.wait(
                {stop_task, wake_task}, return_when=asyncio.FIRST_COMPLETED
            )
            for t in pending:
                t.cancel()
        except asyncio.CancelledError:
            stop_task.cancel()
            wake_task.cancel()
            raise


def start_worker() -> asyncio.Task:
    global _worker_task, _stop_event, _wake_event, _worker_loop_ref
    if _worker_task is not None and not _worker_task.done():
        return _worker_task
    _fail_interrupted_jobs()
    _worker_loop_ref = asyncio.get_running_loop()
    _stop_event = asyncio.Event()
    _wake_event = asyncio.Event()
    _wake_event.set()  # Drain any jobs already queued before worker started.
    _worker_task = asyncio.create_task(_worker_loop(_stop_event, _wake_event))
    return _worker_task


async def stop_worker():
    global _worker_task, _stop_event, _wake_event, _worker_loop_ref
    if _stop_event is not None:
        _stop_event.set()
    if _worker_task is not None:
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    _worker_task = None
    _stop_event = None
    _wake_event = None
    _worker_loop_ref = None
