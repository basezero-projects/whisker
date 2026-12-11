"""FastAPI app — routes + static frontend mount + background job dispatch."""
import asyncio
import hashlib
import hmac as _hmac
import json as _json_mod
import logging
import os
import ipaddress
import math
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.concurrency import run_in_threadpool

from typing import Optional

from backend import claude as claude_api
from backend import cleanup, config, db, settings as settings_mod, transcribe, visual_export
from backend import credentials, gemini_media, studio
from backend import observability
from backend import jobqueue as job_queue
from backend.url_utils import normalize_url, validate_http_url

observability.init()

_FRONTEND_DIST = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "dist"
)

db.init_schema()

_log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup
    # One-shot sweep on boot to clean up anything left from a previous crash,
    # then a periodic sweep every 30 min in case the app stays open all day.
    cleanup.sweep_audio_cache()
    # Startup only: lease folders and partial uploads are in use while requests
    # run, and the desktop app hard-kills the engine on close, so this is the
    # only cleanup they ever get.
    from backend import studio_media
    try:
        studio_media.sweep_leftovers()
    except Exception:
        traceback.print_exc()
    visual_export.recover_interrupted()

    # If the app crashed mid-transcription last run, any row left at
    # status='pending' would otherwise be stuck forever. Flip them to error
    # with a clear message so the user can retry.
    try:
        n = db.mark_orphaned_pending_as_error()
        if n > 0:
            print(f"[whisker] Marked {n} orphaned pending transcripts as error on startup.")
    except Exception:
        traceback.print_exc()

    # Optional: preload the Whisper model at startup instead of lazy-loading on
    # the first transcription. Set WHISKER_PRELOAD_MODEL=1 to enable. Runs on a
    # daemon thread so uvicorn can start accepting connections immediately; a
    # preload failure never blocks startup — lazy load still works on demand.
    if os.environ.get("WHISKER_PRELOAD_MODEL", "").lower() in ("1", "true", "yes"):
        s = settings_mod.current()
        device = settings_mod.resolve_device(s)
        compute = settings_mod.resolve_compute(s)
        print(f"[whisker] Preloading Whisper model: {s.model} on {device}/{compute}")

        def _preload():
            try:
                transcribe.get_model()
                print(f"[whisker] Whisper model preload complete.")
            except Exception:
                traceback.print_exc()
                print(f"[whisker] Whisper model preload failed — will lazy-load on first transcription.")

        threading.Thread(target=_preload, daemon=True).start()

    async def _periodic():
        while True:
            await asyncio.sleep(1800)
            await asyncio.to_thread(cleanup.sweep_audio_cache)

    periodic_task = asyncio.create_task(_periodic())

    # Start the in-proc queue worker. It runs for the lifetime of the app.
    job_queue.start_worker()

    yield  # <-- app runs

    # shutdown
    periodic_task.cancel()
    try:
        await periodic_task
    except asyncio.CancelledError:
        pass
    await job_queue.stop_worker()


app = FastAPI(title="Whisker", lifespan=lifespan)

from backend.auth import HmacMiddleware
app.add_middleware(HmacMiddleware)
from backend.studio_routes import router as studio_router
from backend.studio_media import router as studio_media_router
app.include_router(studio_router)
app.include_router(studio_media_router)


@app.get("/api/internal/health")
def internal_health():
    return {"ok": True}


class TranscribeRequest(BaseModel):
    url: str
    force: Optional[bool] = False
    visual_mode: bool = False


class TranscribeFileRequest(BaseModel):
    path: str
    title: Optional[str] = None
    visual_mode: bool = False


class SaveMediaKeyRequest(BaseModel):
    api_key: str


# File extensions accepted for local-file drop-and-transcribe. ffmpeg (which
# faster-whisper delegates audio decoding to) handles all of these; reject
# anything else with a 400 so we don't feed junk into the transcription
# pipeline.
_LOCAL_FILE_EXT_ALLOWLIST = {
    ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".mp4",
    ".mkv", ".mov", ".webm", ".avi", ".aac", ".opus",
}

_MEDIA_UPLOAD_EXT_ALLOWLIST = {
    ".aac", ".avi", ".flac", ".m4a", ".mov", ".mp3", ".mp4",
    ".mpeg", ".mpg", ".ogg", ".opus", ".wav", ".webm",
}
_MAX_MEDIA_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
_MAX_MEDIA_REQUEST_BYTES = _MAX_MEDIA_UPLOAD_BYTES + 1024 * 1024
_MAX_MEDIA_QUESTION_CHARS = 4_000
_MAX_MEDIA_URL_CHARS = 2_048
_MAX_GEMINI_API_KEY_CHARS = 512
_MAX_MEDIA_CONTEXT_CHARS = 3_500


def _clean_media_details(mode: Optional[str], playback_seconds: Optional[float]) -> str:
    if playback_seconds is not None and (
        not math.isfinite(playback_seconds) or playback_seconds < 0 or playback_seconds > 86_400
    ):
        raise HTTPException(400, "playback_seconds must be between 0 and 86,400")
    clean_mode = (mode or "").strip()
    if clean_mode and clean_mode not in {"music", "tutorial", "transcribe", "ask"}:
        raise HTTPException(400, "unknown Studio mode")
    return clean_mode


def _load_media_session(session_id: int) -> tuple[dict, list[dict]]:
    # The engine owns the history so one long saved answer can never make a
    # request too big to send; the app only says which session it is.
    saved = studio.get_session(session_id)
    if saved is None:
        raise HTTPException(404, "Studio session not found")
    return saved["session"], saved["turns"]


def _media_question_with_context(
    question: str,
    turns: list[dict],
    clean_mode: str,
    playback_seconds: Optional[float],
) -> str:
    lines = []
    for turn in turns[-8:]:
        content = (turn.get("content") or "").strip()
        if content:
            lines.append(f"{turn['role']}: {content[:1_000]}")
    while lines and len("\n".join(lines)) > _MAX_MEDIA_CONTEXT_CHARS:
        lines.pop(0)
    context_text = "\n".join(lines)

    details = []
    if clean_mode:
        details.append(f"Studio mode: {clean_mode}")
    if playback_seconds is not None:
        details.append(f"Current playback position: {playback_seconds:.3f} seconds")
    if context_text:
        details.append(f"Recent conversation:\n{context_text}")
    if not details:
        return question
    return "\n\n".join([*details, f"Current question: {question}"])


def _extract_host_header(host_header: str) -> str:
    """Strictly extract the bare hostname from an HTTP Host header.

    Rejects userinfo (`@`), paths, whitespace, or malformed IPv6 literals so
    values like `evil.com@127.0.0.1:8765` are never mistaken for loopback.
    """
    raw = (host_header or "").strip()
    if not raw or any(ch in raw for ch in ("@", "/", "\\", " ", "\t", "\r", "\n")):
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        if end <= 1:
            return ""
        rest = raw[end + 1:]
        if rest and (not rest.startswith(":") or not rest[1:].isdigit()):
            return ""
        return raw[1:end].lower()
    if raw.count(":") > 1:
        return ""
    host, _, port = raw.partition(":")
    if port and not port.isdigit():
        return ""
    return host.lower()


def _extract_origin_host(origin: str) -> str:
    raw = (origin or "").strip()
    if not raw or "@" in raw:
        return ""
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return ""
    return parsed.hostname.lower()


def _is_loopback_host(host: str) -> bool:
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
        if address.is_loopback:
            return True
        return bool(address.version == 6 and address.ipv4_mapped and address.ipv4_mapped.is_loopback)
    except ValueError:
        return False


def _is_loopback_mode() -> bool:
    bind_host = os.environ.get("WHISKER_HOST", config.HOST).strip()
    return _is_loopback_host(bind_host)


def _is_testclient_request(client_host: str, request_host: str) -> bool:
    return client_host == "testclient" and request_host == "testserver"


def _require_loopback(request: Request) -> None:
    """Keep BYOK media analysis on the desktop engine's loopback surface."""
    host = request.client.host if request.client else ""
    if _is_loopback_host(host):
        return
    raise HTTPException(403, "media analysis is available from the desktop app only")


@app.middleware("http")
async def protect_api_routes(request: Request, call_next):
    """Protect all /api/* routes against DNS rebinding, cross-site CSRF, and remote abuse."""
    path = request.url.path
    if not path.startswith("/api/") or path == "/api/about" or path.startswith("/api/internal/"):
        return await call_next(request)

    is_local_media_route = path.startswith("/api/media/") or path.startswith("/api/studio/")
    is_local_file_route = path == "/api/transcribe-file"

    client_host = request.client.host if request.client else ""
    request_host = _extract_host_header(request.headers.get("host", ""))
    origin = request.headers.get("origin")
    origin_host = _extract_origin_host(origin) if origin else ""
    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()

    if is_local_media_route:
        if not _is_loopback_host(client_host) or not _is_loopback_host(request_host):
            return JSONResponse(
                {"detail": "media analysis is available from the desktop app only"},
                status_code=403,
            )
        if (origin and not _is_loopback_host(origin_host)) or sec_fetch_site == "cross-site":
            return JSONResponse(
                {"detail": "cross-origin media requests are not allowed"},
                status_code=403,
            )
        if request.method in {"POST", "PUT", "PATCH"}:
            content_length = request.headers.get("content-length")
            try:
                request_size = int(content_length or "")
            except ValueError:
                request_size = -1
            if request_size < 0:
                return JSONResponse({"detail": "Content-Length is required"}, status_code=411)
            if request_size > _MAX_MEDIA_REQUEST_BYTES:
                return JSONResponse(
                    {"detail": "media request is larger than the 2 GB upload limit"},
                    status_code=413,
                )
        return await call_next(request)

    if not request_host:
        return JSONResponse({"detail": "invalid Host header"}, status_code=403)

    if sec_fetch_site == "cross-site":
        return JSONResponse({"detail": "cross-site requests are not allowed"}, status_code=403)

    in_testclient = _is_testclient_request(client_host, request_host)

    if is_local_file_route:
        if not _is_loopback_mode():
            return JSONResponse(
                {"detail": "local file transcription is disabled in network server mode"},
                status_code=403,
            )
        if not in_testclient and (not _is_loopback_host(client_host) or not _is_loopback_host(request_host)):
            return JSONResponse(
                {"detail": "local file transcription is available from localhost only"},
                status_code=403,
            )

    if _is_loopback_mode():
        if not in_testclient and (not _is_loopback_host(client_host) or not _is_loopback_host(request_host)):
            return JSONResponse({"detail": "requests must target localhost"}, status_code=403)
        if origin and not _is_loopback_host(origin_host):
            return JSONResponse({"detail": "cross-origin requests are not allowed"}, status_code=403)
    else:
        if origin and origin_host != request_host:
            return JSONResponse({"detail": "cross-origin requests are not allowed"}, status_code=403)

    return await call_next(request)


def _remove_temp_upload(path: Path) -> None:
    # Must never replace the request's answer or its real error. A file another
    # program still holds open is left for the startup sweep.
    try:
        path.unlink(missing_ok=True)
    except OSError:
        _log.warning("Could not remove temporary upload %s", path, exc_info=True)


async def _save_media_upload(upload: UploadFile) -> Path:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in _MEDIA_UPLOAD_EXT_ALLOWLIST:
        allowed = ", ".join(sorted(_MEDIA_UPLOAD_EXT_ALLOWLIST))
        raise HTTPException(400, f"unsupported media file; allowed extensions: {allowed}")

    temp_path: Optional[Path] = None
    target = None
    size = 0
    try:
        # Writes go through the threadpool so a 2 GB upload never blocks the event loop.
        target = await run_in_threadpool(
            tempfile.NamedTemporaryFile, prefix="whisker-media-", suffix=suffix, delete=False
        )
        temp_path = Path(target.name)
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > _MAX_MEDIA_UPLOAD_BYTES:
                raise HTTPException(413, "media file is larger than the 2 GB upload limit")
            await run_in_threadpool(target.write, chunk)
        if size == 0:
            raise HTTPException(400, "media file is empty")
        target.close()
        return temp_path
    except BaseException:
        if target is not None:
            target.close()
        if temp_path is not None:
            _remove_temp_upload(temp_path)
        raise
    finally:
        await upload.close()


class PlaylistRequest(BaseModel):
    url: str


class PlaylistSubmitRequest(BaseModel):
    urls: list[str]
    tag_name: Optional[str] = None
    visual_mode: bool = False


class EditTextRequest(BaseModel):
    text: str


class EditTitleRequest(BaseModel):
    title: str


class AskClaudeRequest(BaseModel):
    instruction: Optional[str] = None
    model: Optional[claude_api.Model] = None


class CreateTagRequest(BaseModel):
    name: str


class SetTagsRequest(BaseModel):
    tag_ids: list[int]


class CreateRuleRequest(BaseModel):
    tag_id: int
    keyword: str


class SettingsUpdate(BaseModel):
    model: str
    device: str
    compute: str


def _queue_visual(tid: int) -> dict:
    return visual_export.dispatch(tid)


@app.post("/api/transcribe")
def start_transcribe(req: TranscribeRequest):
    try:
        url = validate_http_url(req.url)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not req.force:
        existing = db.find_by_url(url)
        if existing is not None:
            if req.visual_mode and existing.get("status") == "done":
                _queue_visual(existing["id"])
            return {**existing, "duplicate": True}
    tid = db.create_transcript(url=url)
    if req.visual_mode:
        visual_export.mark_pending(tid)
    job_queue.enqueue("transcribe.url", {"transcript_id": tid, "url": url,
                                         "visual_mode": req.visual_mode})
    return {"id": tid, "status": "pending", "duplicate": False}


@app.post("/api/transcribe-file")
def start_transcribe_file(req: TranscribeFileRequest):
    """Transcribe a local audio/video file directly (skips yt-dlp).

    Resolves symlinks before validating the extension allowlist so a symlink
    cannot bypass the file-type restriction.
    """
    raw_path = (req.path or "").strip()
    if not raw_path:
        raise HTTPException(400, "path is required")
    try:
        resolved = Path(raw_path).resolve(strict=True)
    except OSError as exc:
        raise HTTPException(400, "file not found") from exc
    if not resolved.is_file():
        raise HTTPException(400, "path must point to a regular file")
    ext = resolved.suffix.lower()
    if ext not in _LOCAL_FILE_EXT_ALLOWLIST:
        raise HTTPException(
            400,
            f"unsupported file extension: {ext or '(none)'}; "
            f"allowed: {', '.join(sorted(_LOCAL_FILE_EXT_ALLOWLIST))}",
        )

    abs_path = str(resolved)
    file_url = "file://" + abs_path.replace("\\", "/")
    existing = db.find_by_url(file_url)
    if existing is not None:
        if req.visual_mode and existing.get("status") == "done":
            _queue_visual(existing["id"])
        return {**existing, "duplicate": True}

    title = (req.title or "").strip() or resolved.name
    tid = db.create_transcript(url=file_url, title=title)
    db.set_source_path(tid, abs_path)
    if req.visual_mode:
        visual_export.mark_pending(tid)
    job_queue.enqueue("transcribe.file", {"transcript_id": tid, "path": abs_path,
                                           "title": title, "visual_mode": req.visual_mode})
    return {"id": tid, "status": "pending", "duplicate": False}


@app.get("/api/media/status")
def media_status(request: Request):
    _require_loopback(request)
    saved_key = credentials.load_gemini_api_key()
    environment_key = os.environ.get("GEMINI_API_KEY", "").strip()
    return {"configured": bool(saved_key or environment_key)}


@app.put("/api/media/key")
def save_media_key(req: SaveMediaKeyRequest, request: Request):
    _require_loopback(request)
    api_key = req.api_key.strip()
    if not api_key:
        raise HTTPException(400, "Gemini API key is required")
    if len(api_key) > _MAX_GEMINI_API_KEY_CHARS:
        raise HTTPException(400, "Gemini API key is too long")
    try:
        credentials.save_gemini_api_key(api_key)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (OSError, RuntimeError):
        raise HTTPException(500, "Whisker could not securely save the Gemini API key")
    return {"configured": True}


@app.delete("/api/media/key", status_code=204)
def delete_media_key(request: Request):
    _require_loopback(request)
    try:
        credentials.delete_gemini_api_key()
    except (OSError, RuntimeError):
        raise HTTPException(500, "Whisker could not remove the saved Gemini API key")
    return Response(status_code=204)


@app.post("/api/media/ask")
async def ask_media(
    request: Request,
    question: str = Form(""),
    api_key: Optional[str] = Form(None),
    url: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    session_id: Optional[int] = Form(None),
    mode: Optional[str] = Form(None),
    playback_seconds: Optional[float] = Form(None),
    turn_content: Optional[str] = Form(None),
):
    _require_loopback(request)

    clean_question = question.strip()
    if not clean_question:
        raise HTTPException(400, "question is required")
    if len(clean_question) > _MAX_MEDIA_QUESTION_CHARS:
        raise HTTPException(400, f"question must be {_MAX_MEDIA_QUESTION_CHARS:,} characters or fewer")

    clean_url = (url or "").strip()
    source_count = sum((bool(clean_url), file is not None, session_id is not None))
    if source_count != 1:
        raise HTTPException(400, "provide exactly one media file, YouTube URL, or Studio session")
    if len(clean_url) > _MAX_MEDIA_URL_CHARS:
        raise HTTPException(400, "URL is too long")

    clean_mode = _clean_media_details(mode, playback_seconds)
    persisted_question = (turn_content or clean_question).strip()
    if len(persisted_question) > _MAX_MEDIA_QUESTION_CHARS:
        raise HTTPException(400, f"turn_content must be {_MAX_MEDIA_QUESTION_CHARS:,} characters or fewer")

    clean_key = (
        api_key
        or credentials.load_gemini_api_key()
        or os.environ.get("GEMINI_API_KEY", "")
    ).strip()
    if not clean_key:
        raise HTTPException(400, "enter a Gemini API key or set GEMINI_API_KEY")
    if len(clean_key) > _MAX_GEMINI_API_KEY_CHARS:
        raise HTTPException(400, "Gemini API key is too long")

    session_row: Optional[dict] = None
    turns: list[dict] = []
    if session_id is not None:
        # A blocking SQLite read, so it runs off the event loop and only for an otherwise valid request.
        session_row, turns = await run_in_threadpool(_load_media_session, session_id)
    provider_question = _media_question_with_context(clean_question, turns, clean_mode, playback_seconds)

    temp_path: Optional[Path] = None
    try:
        media: Path | str
        if file is not None:
            temp_path = await _save_media_upload(file)
            media = temp_path
            result = await gemini_media.ask_media(
                media=media,
                question=provider_question,
                api_key=clean_key,
            )
        elif session_row is not None:
            if session_row["source_type"] == "youtube":
                media = session_row.get("source_url") or ""
                result = await gemini_media.ask_media(
                    media=media,
                    question=provider_question,
                    api_key=clean_key,
                )
            else:
                from backend.studio_media import leased_original
                async with leased_original(session_id) as media:
                    result = await gemini_media.ask_media(
                        media=media,
                        question=provider_question,
                        api_key=clean_key,
                    )
        else:
            media = clean_url
            result = await gemini_media.ask_media(
                media=media,
                question=provider_question,
                api_key=clean_key,
            )
        if session_id is not None:
            await run_in_threadpool(
                studio.add_exchange,
                session_id,
                question=persisted_question,
                answer=result["answer"],
                timestamps=result.get("timestamps", []),
                playback_seconds=playback_seconds,
            )
        return result
    except gemini_media.GeminiMediaError as exc:
        upstream_status = exc.status_code
        if upstream_status in {400, 401, 403, 404, 408, 413, 429}:
            status_code = upstream_status
        else:
            status_code = 502
        raise HTTPException(status_code, str(exc)) from exc
    finally:
        if temp_path is not None:
            _remove_temp_upload(temp_path)


@app.post("/api/playlist/preview")
def preview_playlist(req: PlaylistRequest):
    """Expand a playlist/channel URL without downloading. Flags which entries
    are already in the library so the UI can pre-check only the new ones."""
    try:
        clean_url = validate_http_url(req.url)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    try:
        meta = transcribe.fetch_playlist_items(clean_url)
    except Exception as e:
        raise HTTPException(400, f"Couldn't expand URL as a playlist/channel: {e}")
    for item in meta["items"]:
        item["url"] = normalize_url(item["url"])
        existing = db.find_by_url(item["url"])
        item["existing_id"] = existing["id"] if existing else None
    return meta


@app.post("/api/playlist/submit")
def submit_playlist(req: PlaylistSubmitRequest):
    """Queue a batch of URLs (typically from a playlist preview), optionally
    tagging them all with a shared tag."""
    validated_urls: list[str] = []
    for raw in req.urls:
        try:
            validated_urls.append(validate_http_url(raw))
        except ValueError as e:
            raise HTTPException(400, f"Invalid URL in playlist: {e}") from e

    tag_id: Optional[int] = None
    if req.tag_name and req.tag_name.strip():
        tag = db.create_tag(req.tag_name.strip())  # upsert
        tag_id = tag["id"]
    created = 0
    skipped_ids: list[int] = []
    for url in validated_urls:
        existing = db.find_by_url(url)
        if existing is not None:
            if req.visual_mode and existing.get("status") == "done":
                _queue_visual(existing["id"])
            if tag_id is not None:
                db.add_tag_to_transcript(existing["id"], tag_id)
            skipped_ids.append(existing["id"])
            continue
        tid = db.create_transcript(url=url)
        if req.visual_mode:
            visual_export.mark_pending(tid)
        if tag_id is not None:
            db.add_tag_to_transcript(tid, tag_id)
        job_queue.enqueue("transcribe.url", {"transcript_id": tid, "url": url,
                                             "visual_mode": req.visual_mode})
        created += 1
    return {
        "queued": created,
        "skipped": len(skipped_ids),
        "skipped_ids": skipped_ids,
        "tag_id": tag_id,
    }


def _enqueue_retranscribe(row: dict) -> None:
    tid = row["id"]
    job_queue.cancel_queued_for_transcript(tid)
    visual_export.delete_visuals(tid)
    db.reset_transcript(tid)
    if row.get("source_path"):
        job_queue.enqueue("transcribe.file", {
            "transcript_id": tid,
            "path": row["source_path"],
            "title": row.get("title") or os.path.basename(row["source_path"]),
        })
    else:
        job_queue.enqueue("transcribe.url", {"transcript_id": tid, "url": row["url"]})


@app.post("/api/transcripts/{tid}/retranscribe")
def retranscribe(tid: int):
    row = db.get_transcript(tid)
    if row is None:
        raise HTTPException(404, "transcript not found")
    _enqueue_retranscribe(row)
    return {"ok": True}


@app.post("/api/transcripts/retranscribe-errored")
def retranscribe_all_errored():
    rows = db.list_errored_transcripts()
    for r in rows:
        _enqueue_retranscribe(r)
    return {"queued": len(rows)}


def _handle_transcribe_url(payload: dict):
    tid = payload["transcript_id"]
    url = payload["url"]

    def progress(phase: str):
        db.set_phase(tid, phase)

    result = transcribe.run_pipeline(url, progress_cb=progress, transcript_id=tid)
    db.set_title(tid, result["title"])
    if result.get("audio_path"):
        from pathlib import Path as _Path
        abs_path = _Path(result["audio_path"])
        audio_root = _Path(config.AUDIO_CACHE)
        try:
            rel = abs_path.relative_to(audio_root)
            db.set_blob_key(tid, rel.as_posix())
        except ValueError:
            # Path is outside the audio cache (shouldn't normally happen for
            # URL downloads). Fall back to source_path — _hydrate_with_tags
            # will resolve it directly.
            db.set_source_path(tid, abs_path.as_posix())
    db.set_transcript_text(
        tid,
        text=result["text"],
        segments=result["segments"],
        duration=result["duration"],
    )
    if payload.get("visual_mode"):
        visual_export.dispatch(tid)
    return {"transcript_id": tid, "duration": result.get("duration", 0)}


def _handle_transcribe_file(payload: dict):
    tid = payload["transcript_id"]
    path = payload["path"]
    title = payload["title"]

    def progress(phase: str):
        db.set_phase(tid, phase)

    from pathlib import Path as _Path
    file_path = _Path(path)
    if not file_path.is_file():
        raise job_queue.NonRetryableError(f"Source file not found: {path}")
    result = transcribe.transcribe_file(file_path, progress_cb=progress, transcript_id=tid)
    db.set_title(tid, title)
    # Dropped files live outside the blob root — store the absolute path in
    # source_path so _hydrate_with_tags resolves it directly. blob_key stays
    # NULL for these rows.
    db.set_source_path(tid, path)
    db.set_transcript_text(
        tid,
        text=result["text"],
        segments=result["segments"],
        duration=result["duration"],
    )
    if payload.get("visual_mode"):
        visual_export.dispatch(tid)
    return {"transcript_id": tid, "duration": result.get("duration", 0)}


def _post_usage_event(org_id: str, event_type: str, quantity: int, metadata: dict | None = None):
    """Best-effort POST to the gateway's /api/internal/usage. Never blocks job
    completion if the gateway is unreachable."""
    gw = os.environ.get("WHISKER_GATEWAY_URL")
    secret = os.environ.get("WHISKER_INTERNAL_SECRET")
    if not gw or not secret:
        return
    body = _json_mod.dumps({
        "orgId": org_id,
        "eventType": event_type,
        "quantity": quantity,
        "metadata": metadata or {},
    }).encode()
    ts = int(time.time())
    sig = "sha256=" + _hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        f"{gw}/api/internal/usage",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Whisker-Timestamp": str(ts),
            "X-Whisker-Signature": sig,
        },
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except Exception as e:
        print(f"[whisker] gateway usage callback failed: {e}")


def _mark_transcript_final_failure(payload: dict, message: str) -> None:
    tid = payload.get("transcript_id")
    if tid is not None:
        db.mark_error(tid, message[:10_000])
        if payload.get("visual_mode"):
            visual_export.mark_error(tid, "Transcription failed before screenshots could be created.")


def _wrap_handler(inner):
    def _wrapped(payload):
        tid = payload.get("transcript_id")
        result = inner(payload)
        try:
            org_id = payload.get("org_id") or os.environ.get(
                "WHISKER_DEFAULT_ORG_ID", "00000000-0000-0000-0000-000000000000"
            )
            duration = 0
            if isinstance(result, dict):
                duration = int(result.get("duration") or 0)
            _post_usage_event(
                org_id=org_id,
                event_type="transcription.completed",
                quantity=duration,
                metadata={"transcript_id": tid},
            )
        except Exception:
            traceback.print_exc()
        return result
    return _wrapped


job_queue.register_handler("transcribe.url", _wrap_handler(_handle_transcribe_url))
job_queue.register_handler("transcribe.file", _wrap_handler(_handle_transcribe_file))
job_queue.register_final_failure_handler("transcribe.url", _mark_transcript_final_failure)
job_queue.register_final_failure_handler("transcribe.file", _mark_transcript_final_failure)


@app.get("/api/transcripts")
def list_all():
    return db.list_transcripts()


@app.get("/api/transcripts/search")
def search_transcripts_api(q: str = "", limit: int = Query(40, ge=1, le=200)):
    try:
        return db.search_transcripts(q, limit=limit)
    except OperationalError as exc:
        raise HTTPException(400, "invalid search query") from exc


@app.get("/api/transcripts/{tid}")
def get_one(tid: int):
    row = db.get_transcript(tid)
    if row is None:
        raise HTTPException(404)
    return row


@app.get("/api/transcripts/{tid}/visual")
def get_visual(tid: int):
    if db.get_transcript(tid) is None:
        raise HTTPException(404, "transcript not found")
    return visual_export.read_manifest(tid)


@app.post("/api/transcripts/{tid}/visual", status_code=202)
def generate_visual(tid: int):
    row = db.get_transcript(tid)
    if row is None:
        raise HTTPException(404, "transcript not found")
    if row["status"] != "done":
        raise HTTPException(409, "transcript is not ready")
    return _queue_visual(tid)


@app.get("/api/transcripts/{tid}/visual/images/{filename}")
def get_visual_image(tid: int, filename: str):
    path = visual_export.image_path(tid, filename)
    if path is None:
        raise HTTPException(404, "screenshot not found")
    return FileResponse(path, media_type="image/jpeg")


@app.post("/api/transcripts/{tid}/visual-export")
def export_visual(tid: int):
    if db.get_transcript(tid) is None:
        raise HTTPException(404, "transcript not found")
    try:
        return visual_export.export_markdown(tid)
    except visual_export.VisualExportError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.delete("/api/transcripts/{tid}")
def delete_one(tid: int):
    if db.get_transcript(tid) is None:
        raise HTTPException(404)
    job_queue.cancel_queued_for_transcript(tid)
    visual_export.delete_visuals(tid)
    if not db.delete_transcript(tid):
        raise HTTPException(404)
    return {"ok": True}


@app.patch("/api/transcripts/{tid}/text")
def edit_text(tid: int, req: EditTextRequest):
    row = db.get_transcript(tid)
    if row is None:
        raise HTTPException(404)
    if row["status"] != "done":
        raise HTTPException(400, "transcript not ready")
    db.set_text_only(tid, req.text)
    return {"ok": True}


@app.patch("/api/transcripts/{tid}/title")
def edit_title(tid: int, req: EditTitleRequest):
    row = db.get_transcript(tid)
    if row is None:
        raise HTTPException(404)
    title = req.title.strip()
    if not title:
        raise HTTPException(400, "title must not be empty")
    db.set_title(tid, title)
    return {"ok": True}


@app.get("/api/claude/status")
def claude_status():
    """Is the 'Ask Claude' feature available? (SDK installed + API key set.)"""
    return {
        "configured": claude_api.is_configured(),
        "default_model": claude_api.DEFAULT_MODEL,
        "max_output_tokens": claude_api.MAX_OUTPUT_TOKENS,
        "models": ["claude-sonnet-4-6", "claude-opus-4-7"],
    }


@app.post("/api/transcripts/{tid}/ask")
def ask_claude(tid: int, req: AskClaudeRequest):
    try:
        return claude_api.ask_about_transcript(
            transcript_id=tid,
            instruction=req.instruction,
            model=req.model,
        )
    except claude_api.ClaudeError as e:
        raise HTTPException(e.status_code, str(e))


@app.get("/api/claude/usage")
def claude_usage():
    return db.get_claude_usage_summary()


@app.get("/api/tags")
def list_tags():
    return db.list_tags()


@app.post("/api/tags")
def create_tag(req: CreateTagRequest):
    try:
        return db.create_tag(req.name)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/tags/{tag_id}")
def delete_tag(tag_id: int):
    if not db.delete_tag(tag_id):
        raise HTTPException(404)
    return {"ok": True}


@app.put("/api/transcripts/{tid}/tags")
def set_transcript_tags(tid: int, req: SetTagsRequest):
    if db.get_transcript(tid) is None:
        raise HTTPException(404)
    try:
        db.set_transcript_tags(tid, req.tag_ids)
    except IntegrityError as exc:
        raise HTTPException(400, "one or more tag_ids do not exist") from exc
    return {"ok": True}


@app.get("/api/tag-rules")
def list_tag_rules():
    return db.list_tag_rules()


@app.post("/api/tag-rules")
def create_tag_rule(req: CreateRuleRequest):
    try:
        return db.create_tag_rule(req.tag_id, req.keyword)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except IntegrityError as exc:
        raise HTTPException(400, "tag_id does not exist") from exc


@app.delete("/api/tag-rules/{rule_id}")
def delete_tag_rule(rule_id: int):
    if not db.delete_tag_rule(rule_id):
        raise HTTPException(404)
    return {"ok": True}


@app.post("/api/tag-rules/apply-all")
def apply_tag_rules_to_all():
    return db.apply_rules_to_all()


@app.get("/api/settings")
def get_settings():
    s = settings_mod.current()
    return {
        "model": s.model,
        "device": s.device,
        "compute": s.compute,
        "resolved_device": settings_mod.resolve_device(s),
        "resolved_compute": settings_mod.resolve_compute(s),
        "has_cuda": settings_mod.has_cuda(),
        "model_catalog": settings_mod.MODEL_CATALOG,
        "compute_catalog": settings_mod.COMPUTE_CATALOG,
    }


@app.put("/api/settings")
def update_settings(req: SettingsUpdate):
    model_ids = {m["id"] for m in settings_mod.MODEL_CATALOG}
    compute_ids = {c["id"] for c in settings_mod.COMPUTE_CATALOG}
    if req.model not in model_ids:
        raise HTTPException(400, f"unknown model: {req.model}")
    if req.compute not in compute_ids:
        raise HTTPException(400, f"unknown compute type: {req.compute}")
    if req.device not in ("auto", "cuda", "cpu"):
        raise HTTPException(400, f"unknown device: {req.device}")
    new = settings_mod.Settings(model=req.model, device=req.device, compute=req.compute)
    settings_mod.update(new)
    # Force the next transcription to reload the model with the new settings.
    transcribe.invalidate_model()
    return get_settings()


@app.post("/api/internal/transcribe")
async def internal_start_transcribe(
    req: TranscribeRequest,
    x_whisker_org: str = Header(...),
):
    """Gateway-originated transcribe call. HMAC middleware verified the signature."""
    url = normalize_url(req.url)
    if not req.force:
        existing = db.find_by_url(url)
        if existing is not None:
            return {**existing, "duplicate": True}
    tid = db.create_transcript(url=url)
    job_queue.enqueue("transcribe.url", {"transcript_id": tid, "url": url, "org_id": x_whisker_org})
    return {"id": tid, "status": "pending", "duplicate": False, "org": x_whisker_org}


@app.get("/api/internal/jobs/{jid}")
def internal_get_job(jid: int, x_whisker_org: str = Header(...)):
    job = job_queue.get_job(jid)
    if job is None:
        raise HTTPException(404, "job not found")
    return job


@app.get("/api/internal/transcripts")
def internal_list(x_whisker_org: str = Header(...)):
    return db.list_transcripts()


@app.get("/api/internal/transcripts/{tid}")
def internal_get(tid: int, x_whisker_org: str = Header(...)):
    row = db.get_transcript(tid)
    if row is None:
        raise HTTPException(404)
    return row


@app.get("/api/internal/search")
def internal_search(q: str = "", limit: int = 40, x_whisker_org: str = Header(...)):
    return db.search_transcripts(q, limit=limit)


@app.get("/api/transcripts/{tid}/audio")
def get_audio(tid: int):
    """Stream the cached audio file so the inline player can play/seek."""
    row = db.get_transcript(tid)
    if row is None:
        raise HTTPException(404)
    path = row.get("audio_path")
    if not path or not os.path.exists(path):
        raise HTTPException(404, "audio file not available (may have been cleaned up)")
    mime_map = {
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
        ".mp3": "audio/mpeg",
        ".webm": "audio/webm",
        ".opus": "audio/ogg",
        ".ogg": "audio/ogg",
        ".wav": "audio/wav",
        ".aac": "audio/aac",
    }
    ext = os.path.splitext(path)[1].lower()
    return FileResponse(path, media_type=mime_map.get(ext, "application/octet-stream"))


@app.get("/api/about")
def about_info():
    """Public version and project links. Used as the desktop readiness probe
    and for checking a self-hosted engine (no auth required)."""
    payload: dict = {
        "version": "0.19.3",
        "links": {
            "github": "https://github.com/basezero-projects/whisker",
            "docs": "https://github.com/basezero-projects/whisker#readme",
            "releases": "https://github.com/basezero-projects/whisker/releases",
        },
    }
    nonce = os.environ.get("WHISKER_INSTANCE_NONCE")
    if nonce:
        payload["nonce"] = nonce
    return payload


@app.post("/api/model-preload")
def model_preload():
    """Trigger a load of the currently-configured model into memory in a
    background thread. Returns immediately so the caller can poll
    /api/model-status for progress. Idempotent — calling while a load is
    already in flight, or after the model is already ready, is a no-op.

    Used by the Settings dialog "Download model" button so users can pick a
    model and pre-fetch it before transcribing anything.

    Eagerly flips load-state to "loading" BEFORE spawning the worker thread.
    The thread starts a child engine process for the actual Whisper load, so
    ctranslate2's CUDA init can hold that process's GIL without starving
    uvicorn in this parent process.
    """
    state = transcribe.get_load_state()
    if state["state"] == "loading":
        return {"ok": True, "already": "loading"}
    if state["state"] == "ready":
        return {"ok": True, "already": "ready"}

    # Eager state flip so the banner sees "loading" on its very next poll.
    s = settings_mod.current()
    transcribe._load_state.update({
        "state": "loading",
        "model": s.model,
        "device": settings_mod.resolve_device(s),
        "started_at": time.time(),
        "ready_at": None,
        "error": None,
    })

    def _bg():
        try:
            transcribe.warm_model_in_worker()
        except Exception:
            traceback.print_exc()

    threading.Thread(target=_bg, daemon=True, name="model-preload").start()
    return {"ok": True}


@app.get("/api/model-status")
def model_status():
    """Public load-state for the active Whisper model.

    The desktop UI polls this on app launch (and during the gap between
    "transcribe clicked" and "downloading" callback firing) so it can render
    a "Loading transcription model… X.X GB downloaded" banner instead of a
    silent multi-minute "Waiting to start..." state on first run.

    Returns:
      state: "idle" | "loading" | "ready" | "error"
      model: str — model name (e.g. "large-v3-turbo")
      device: str — "cuda" | "cpu"
      bytes_on_disk: int — size of the model cache dir on disk right now,
                     for showing a download progress estimate. 0 if no cache yet.
      error: str | null — populated only when state == "error"
    """
    state = transcribe.get_load_state()
    bytes_on_disk = 0
    try:
        cache_root = config.MODEL_CACHE
        if cache_root.exists():
            for root, _dirs, files in os.walk(cache_root):
                for f in files:
                    try:
                        bytes_on_disk += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
    except Exception:
        pass
    state["bytes_on_disk"] = bytes_on_disk
    return state


@app.get("/favicon.ico")
def favicon():
    svg = os.path.join(_FRONTEND_DIST, "favicon.svg")
    if os.path.exists(svg):
        return FileResponse(svg, media_type="image/svg+xml")
    raise HTTPException(404)


# Static mount last so API routes win (skipped when frontend/dist is not built yet)
if os.path.isdir(_FRONTEND_DIST):
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="static")
