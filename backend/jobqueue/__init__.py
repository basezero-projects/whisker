"""Queue interface re-exporting the local in-process SQLite queue driver."""
from typing import Callable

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
    "NonRetryableError",
    "cancel_queued_for_transcript",
    "enqueue",
    "get_job",
    "has_live_job",
    "register_final_failure_handler",
    "register_handler",
    "run_worker_once",
    "start_worker",
    "stop_worker",
]

Handler = Callable[[dict], dict | None]
