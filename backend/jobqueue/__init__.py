"""Queue interface - re-exports the active driver's public surface.

Driver selection is by DATABASE_URL at import time:
  sqlite://...     -> backend.jobqueue.inproc (single-worker, polling)
  postgresql://... -> backend.jobqueue.procrastinate (multi-worker, SKIP LOCKED)
"""
from typing import Callable

from backend import config


if config.DATABASE_URL.startswith("postgresql") or config.DATABASE_URL.startswith("postgres"):
    from backend.jobqueue.procrastinate import (  # noqa: F401
        enqueue,
        get_job,
        has_live_job,
        register_handler,
        run_worker_once,
        start_worker,
        stop_worker,
    )
else:
    from backend.jobqueue.inproc import (  # noqa: F401
        NonRetryableError,
        cancel_queued_for_transcript,
        enqueue,
        get_job,
        has_live_job,
        register_final_failure_handler,
        register_handler,
        run_worker_once,
        start_worker,
        stop_worker,
    )


__all__ = [
    "NonRetryableError", "cancel_queued_for_transcript",
    "enqueue", "get_job", "has_live_job", "register_final_failure_handler",
    "register_handler", "run_worker_once", "start_worker", "stop_worker",
]

Handler = Callable[[dict], dict | None]
