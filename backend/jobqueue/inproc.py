"""In-process queue driver - single worker polling the `jobs` table.

Safe for desktop / single-node self-host where there's exactly one engine
process. For multi-worker deploys, swap this module with a procrastinate-based
driver in Phase 1 (gateway/hosted tier).
"""
import asyncio
import json
import traceback
from typing import Callable, Optional

from sqlalchemy import select, update, func

from backend.database import SessionLocal
from backend.db import _local_org_id
from backend.models import Job


MAX_ATTEMPTS = 3

_handlers: dict[str, Callable[[dict], dict | None]] = {}
_worker_task: Optional[asyncio.Task] = None
_stop_event: Optional[asyncio.Event] = None  # lazily created when loop available


def register_handler(job_type: str, fn: Callable[[dict], dict | None]) -> None:
    _handlers[job_type] = fn


def enqueue(job_type: str, payload: dict) -> int:
    with SessionLocal() as s:
        j = Job(
            org_id=_local_org_id(s),
            type=job_type,
            payload=json.dumps(payload),
        )
        s.add(j)
        s.commit()
        return j.id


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
    """Pick one queued row, mark it running, return it. Atomic via SQLite's
    default write lock."""
    with SessionLocal() as s:
        row = s.execute(
            select(Job).where(Job.status == "queued").order_by(Job.created_at).limit(1)
        ).scalar_one_or_none()
        if row is None:
            return None
        s.execute(
            update(Job).where(Job.id == row.id).values(
                status="running",
                attempts=Job.attempts + 1,
                updated_at=func.current_timestamp(),
            )
        )
        s.commit()
        return get_job(row.id)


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


async def run_worker_once() -> bool:
    """Run one step: claim+execute one queued job. Returns True if a job ran."""
    job = _claim_next_queued()
    if job is None:
        return False
    handler = _handlers.get(job["type"])
    if handler is None:
        _finish(job["id"], status="error", error=f"no handler registered for {job['type']}")
        return True
    try:
        result = await asyncio.to_thread(handler, job["payload"])
        _finish(job["id"], status="done", result=result if isinstance(result, dict) else None)
    except Exception as e:
        tb = traceback.format_exc()
        err_msg = f"{type(e).__name__}: {e}\n\n{tb}"[:10_000]
        if job["attempts"] < MAX_ATTEMPTS:
            # Requeue for another try; worker loop will pick it up on next poll.
            _requeue(job["id"], error_so_far=err_msg)
        else:
            _finish(job["id"], status="error", error=err_msg)
    return True


def _requeue(jid: int, error_so_far: str):
    """Flip a running job back to queued so the worker retries it."""
    with SessionLocal() as s:
        s.execute(
            update(Job).where(Job.id == jid).values(
                status="queued",
                error=error_so_far,  # keep last error visible while it retries
                updated_at=func.current_timestamp(),
            )
        )
        s.commit()


async def _worker_loop(stop_event: asyncio.Event, poll_interval: float = 0.25):
    while not stop_event.is_set():
        ran = await run_worker_once()
        if not ran:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
            except asyncio.TimeoutError:
                pass


def start_worker() -> asyncio.Task:
    global _worker_task, _stop_event
    if _worker_task is not None and not _worker_task.done():
        return _worker_task
    _fail_interrupted_jobs()
    _stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_worker_loop(_stop_event))
    return _worker_task


async def stop_worker():
    global _worker_task, _stop_event
    if _stop_event is not None:
        _stop_event.set()
    if _worker_task is not None:
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    _worker_task = None
    _stop_event = None
