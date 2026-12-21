"""`whisker-engine` CLI entrypoint.

Subcommands:
  serve     FastAPI app on $HOST:$PORT (default 0.0.0.0:8765)
  worker    Transcription worker loop — polls the jobs table forever
  mcp       stdio MCP server for Claude Code integration
  migrate   Run Alembic migrations up to head

All subcommands read DATABASE_URL, BLOB_URL, WHISPER_* from the environment
(backend.config pulls them at import time).

Docker's CMD is `whisker-engine serve` by default; override with
`docker run … whisker-engine worker` for queue consumers.
"""
from __future__ import annotations

import asyncio
import json
import multiprocessing
import os
import signal
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Optional

import typer
import uvicorn


app = typer.Typer(help="whisker-engine transcription engine CLI", no_args_is_help=True)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    # CRITICAL: declare argtypes/restype on Win32 APIs that return pointer-sized
    # values. Without this, ctypes defaults the return type to C int (32-bit on
    # x64 Windows), which truncates the 64-bit HANDLE returned by OpenProcess.
    # The truncated handle then makes GetExitCodeProcess fail, the watchdog
    # interprets that as "parent dead" and calls os._exit(0) — killing the
    # engine ~2s after boot, every launch. Took finding 7 abandoned PyInstaller
    # _MEI dirs in %TEMP% to spot it.
    #
    # use_last_error=True so we can read GetLastError() to distinguish
    # "PID doesn't exist" (ERROR_INVALID_PARAMETER) from "access denied"
    # (ERROR_ACCESS_DENIED) — without it we'd false-positive treat NULL handle
    # as "alive" universally OR "dead" universally, both wrong.
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL


def _parent_alive(pid: int) -> bool:
    """Return True if the given PID is still running.

    On Windows uses OpenProcess + GetExitCodeProcess. On POSIX uses
    os.kill(pid, 0). Distinguishes "PID gone" (returns False) from "query
    failed" / "access denied" (returns True) — a transient query failure
    must not false-trigger os._exit(0) on a healthy engine.
    """
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        ERROR_INVALID_PARAMETER = 87
        try:
            handle = _kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, pid
            )
        except Exception:
            return True
        if not handle:
            # NULL handle means the call failed. ERROR_INVALID_PARAMETER means
            # the PID itself doesn't exist; any other code (access denied,
            # transient resource issue) — assume alive and don't terminate.
            err = ctypes.get_last_error()
            return err != ERROR_INVALID_PARAMETER
        try:
            exit_code = wintypes.DWORD()
            ok = _kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
            if not ok:
                return True
            return exit_code.value == STILL_ACTIVE
        finally:
            _kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True  # process exists, we just can't signal it
        except OSError:
            return True  # transient, don't kill on it


def _terminate_self(reason: str) -> None:
    """Write a shutdown breadcrumb and exit this engine process immediately.

    On POSIX, if this process is the leader of its own process group, signal
    the group with SIGTERM first so child workers terminate alongside it.
    """
    try:
        sys.stderr.write(f"[whisker-engine] {reason}\n")
        sys.stderr.flush()
    except Exception:
        pass
    if sys.platform != "win32":
        try:
            pid = os.getpid()
            if os.getpgid(0) == pid:
                os.killpg(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    os._exit(0)


def _start_stdin_eof_watchdog() -> None:
    """Exit immediately when the desktop host closes stdin or dies.

    Started before migrations so an orphaned engine exits right away even if
    the host crashes during cold startup.
    """
    def _watch() -> None:
        try:
            stream = getattr(sys.stdin, "buffer", sys.stdin)
            if stream is None:
                return
            try:
                fd = stream.fileno()
            except Exception:
                fd = None
            if fd is not None:
                while True:
                    chunk = os.read(fd, 1024)
                    if not chunk:
                        break
            else:
                while True:
                    chunk = stream.read(1024)
                    if not chunk:
                        break
        except Exception:
            pass
        _terminate_self("stdin closed, self-terminating")

    t = threading.Thread(target=_watch, daemon=True, name="stdin-eof-watchdog")
    t.start()


def _start_parent_watchdog(parent_pid: int, poll_interval: float = 2.0) -> None:
    """Spawn a daemon thread that hard-exits this process if `parent_pid` dies.

    Backup watchdog alongside stdin EOF watching: requires THREE consecutive
    "dead" ticks (~6s) before exiting so a transient OS query hiccup cannot
    bring down a healthy engine.
    """
    REQUIRED_DEAD_TICKS = 3

    def _watch() -> None:
        dead_streak = 0
        while True:
            time.sleep(poll_interval)
            if _parent_alive(parent_pid):
                dead_streak = 0
                continue
            dead_streak += 1
            if dead_streak >= REQUIRED_DEAD_TICKS:
                _terminate_self(
                    f"parent PID {parent_pid} gone for {REQUIRED_DEAD_TICKS} ticks, self-terminating"
                )

    t = threading.Thread(target=_watch, daemon=True, name="parent-watchdog")
    t.start()


@app.command()
def serve(
    host: str = typer.Option(
        os.environ.get("WHISKER_HOST", "127.0.0.1"),
        help="Bind address (defaults to 127.0.0.1 loopback; containers set WHISKER_HOST=0.0.0.0).",
    ),
    port: int = typer.Option(
        int(os.environ.get("WHISKER_PORT", "8765")),
        help="HTTP port.",
    ),
    log_level: str = typer.Option("info"),
    parent_pid: Optional[int] = typer.Option(
        None,
        "--parent-pid",
        help="If set, self-terminate when this PID dies so the engine sidecar never outlives the desktop shell.",
    ),
    watch_stdin: bool = typer.Option(
        False,
        "--watch-stdin",
        help="If set, self-terminate immediately when stdin reaches EOF.",
    ),
):
    """Run the FastAPI app via uvicorn.

    Runs Alembic migrations first (idempotent; no-ops on up-to-date DBs).
    This is what makes the PyInstaller-packed sidecar a one-step launch:
    users have no separate Python install to run `migrate` themselves.
    """
    if watch_stdin:
        _start_stdin_eof_watchdog()
    if parent_pid is not None:
        _start_parent_watchdog(parent_pid)
    from backend import observability
    observability.init()
    from backend import database
    database.run_migrations()
    uvicorn.run(
        "backend.main:app",
        host=host,
        port=port,
        log_level=log_level,
    )


async def _run_worker_forever() -> None:
    """Register handlers and block on the worker loop until SIGINT.

    Imports backend.main for the side effect of registering its queue
    handlers (`transcribe.url`, `transcribe.file`).
    """
    from backend import main as _main  # noqa: F401 — registers handlers
    from backend import jobqueue as job_queue

    job_queue.start_worker()
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await job_queue.stop_worker()


@app.command()
def worker():
    """Start the transcription worker loop. Blocks forever."""
    from backend import observability
    observability.init()
    import backend.cli as _self
    asyncio.run(_self._run_worker_forever())


def _emit_worker_event(payload: dict) -> None:
    print(json.dumps(payload, separators=(",", ":")), flush=True)


def _exit_worker(code: int = 0) -> None:
    """Exit a one-shot worker without risking CUDA teardown on supported hosts.

    CPython finalization destructs the module-global ctranslate2 model held in
    `transcribe._model`, and that CUDA teardown fastfails with
    STATUS_STACK_BUFFER_OVERRUN (0xC0000409, seen by the parent as exit
    3221226505). It happens after the worker has already finished its job and
    written its result, so the parent throws away a complete transcript over a
    crash in code that only exists to free memory the OS is about to reclaim
    anyway. Reproduces reliably on long audio (a 72 minute file), never on
    short clips.

    macOS has no CUDA teardown and needs Python finalizers to unlink the
    named semaphores created during transcription.
    """
    if sys.platform == "darwin":
        sys.exit(code)

    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(code)


@app.command("model-warm-worker")
def model_warm_worker(
    parent_pid: Optional[int] = typer.Option(None, "--parent-pid"),
):
    """Helper process: load the configured transcription model outside uvicorn."""
    if parent_pid is not None:
        _start_parent_watchdog(parent_pid)

    from backend import settings as settings_mod, transcribe

    s = settings_mod.current()
    device = settings_mod.resolve_device(s)
    _emit_worker_event({
        "event": "load_state",
        "state": "loading",
        "model": s.model,
        "device": device,
    })
    try:
        transcribe.get_model()
    except Exception:
        traceback.print_exc()
        _exit_worker(1)
    _emit_worker_event({
        "event": "load_state",
        "state": "ready",
        "model": s.model,
        "device": device,
    })
    _exit_worker(0)


@app.command("transcribe-file-worker")
def transcribe_file_worker(
    input_path: Path = typer.Option(
        ...,
        "--input-path",
        exists=True,
        file_okay=True,
        dir_okay=False,
    ),
    output_path: Path = typer.Option(..., "--output-path"),
    parent_pid: Optional[int] = typer.Option(None, "--parent-pid"),
):
    """Helper process: load Whisper and transcribe one local audio file."""
    if parent_pid is not None:
        _start_parent_watchdog(parent_pid)

    from backend import transcribe

    def progress(phase: str) -> None:
        _emit_worker_event({"event": "phase", "phase": phase})

    def on_pct(pct: float) -> None:
        _emit_worker_event({"event": "progress", "pct": round(pct, 4)})

    try:
        result = transcribe._transcribe_file_in_process(
            input_path,
            progress_cb=progress,
            pct_cb=on_pct,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(result), encoding="utf-8")
    except Exception:
        # Print before exiting: Typer's own handler would render the
        # traceback during shutdown, which is exactly the path that fastfails
        # and would replace a real error with a meaningless 0xC0000409.
        traceback.print_exc()
        _exit_worker(1)
    _exit_worker(0)


@app.command()
def mcp():
    """Run the stdio MCP server (Claude Code integration)."""
    from backend import mcp_server

    mcp_server.run()


@app.command()
def migrate():
    """Run Alembic migrations up to head against $DATABASE_URL."""
    from backend.database import run_migrations

    run_migrations()
    typer.echo("migrations applied")


if __name__ == "__main__":
    # On macOS the frozen executable also starts Python's resource tracker.
    # Let PyInstaller handle its interpreter arguments before Typer sees them.
    multiprocessing.freeze_support()
    app()
