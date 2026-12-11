"""Local originals shared by Studio playback, Gemini questions and transcription."""
from contextlib import asynccontextmanager
import hashlib
import logging
import os
from pathlib import Path
import shutil
import tempfile
from threading import RLock
import time

import anyio
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from backend import config, db
from backend.gemini_media import _MEDIA_MIME_TYPES

router = APIRouter(prefix="/api/studio/sessions")
_log = logging.getLogger(__name__)
# Held only for short filesystem decisions. Never hash or copy a large file under it:
# request handlers take it on the event loop's behalf.
_lock = RLock()
_MAX_BYTES = 2 * 1024**3
_LEASE_PREFIX = "studio-lease-"
# Another engine can share this app data and temp folder (a dev engine next to the installed
# one), and its requests may be using these leftovers right now. Windows protects a file only
# while it is open, so the sweep removes only leftovers older than any request.
_LEFTOVER_AGE = 6 * 60 * 60


def _folder(session_id):
    return config.APP_DATA / "studio-originals" / str(int(session_id))


def _original(session_id):
    folder = _folder(session_id)
    path = next(folder.glob("original.*"), None)
    if path is None:
        raise HTTPException(404, "Reattach the original file to play this session.")
    return path


def _check_source(session_id):
    from backend.studio import get_session
    session = get_session(session_id, include_children=False)
    if session is None:
        raise HTTPException(404, "Studio session not found")
    if session["source_type"] != "file":
        raise HTTPException(409, "This session uses a YouTube video.")
    return session


def _remove_file(path):
    # Windows refuses to delete a file the player or the transcription worker has open.
    # The database is the source of truth, so a stuck file is logged and left for the startup sweep.
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        _log.warning("Could not remove %s", path, exc_info=True)


def _remove_tree(path):
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        pass
    except OSError:
        _log.warning("Could not remove %s", path, exc_info=True)


def _identity(path):
    # Name, size and mtime_ns together tell whether the file we hashed is still the one on disk.
    info = path.stat()
    return (path.name, info.st_size, info.st_mtime_ns)


def _hash_file(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").digest()


def _save(session_id, filename, stream):
    suffix = Path(filename or "").suffix.lower()
    if suffix not in _MEDIA_MIME_TYPES:
        raise HTTPException(400, "Choose a supported audio or video file.")
    _check_source(session_id)
    folder = _folder(session_id)
    folder.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    stage = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".upload") as output:
            stage = Path(output.name)
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > _MAX_BYTES:
                    raise HTTPException(413, "Choose a file under 2 GB.")
                digest.update(chunk)
                output.write(chunk)
        if not size:
            raise HTTPException(400, "This file is empty.")
        uploaded = digest.digest()
        hashed = None  # (identity, digest) of an existing original, computed outside the lock
        while True:
            with _lock:
                _check_source(session_id)
                existing = next(folder.glob("original.*"), None)
                if existing is None:
                    stage.replace(folder / ("original" + suffix))
                    return {"stored": True, "size": size}
                if existing.suffix != suffix:
                    raise HTTPException(409, "This session belongs to another file. Open a new session for this file.")
                identity = _identity(existing)
                if hashed is not None and hashed[0] == identity:
                    if hashed[1] != uploaded:
                        raise HTTPException(409, "This session belongs to another file. Open a new session for this file.")
                    return {"stored": True, "size": size}
            # Hashing a 2 GB original takes seconds. If it was replaced or deleted
            # meanwhile, the loop looks at the new state instead of trusting the old hash.
            try:
                hashed = (identity, _hash_file(existing))
            except FileNotFoundError:
                hashed = None
    finally:
        if stage:
            _remove_file(stage)


@router.put("/{session_id}/media")
async def upload_original(session_id: int, file: UploadFile = File(...)):
    try:
        return await run_in_threadpool(_save, session_id, file.filename, file.file)
    finally:
        await file.close()


@router.api_route("/{session_id}/media", methods=["GET", "HEAD"])
def play_original(session_id: int):
    _check_source(session_id)
    source = _original(session_id)
    return FileResponse(source, media_type=_MEDIA_MIME_TYPES[source.suffix],
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"})


def _link_or_copy(source: Path, target: Path) -> None:
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def _open_lease(session_id):
    with _lock:
        source = _original(session_id)
        # Keep the bytes available if the session is removed during the Google request.
        directory = tempfile.TemporaryDirectory(prefix=_LEASE_PREFIX, dir=config.APP_DATA)
        try:
            link = Path(directory.name) / source.name
            _link_or_copy(source, link)
        except BaseException:
            _close_lease(directory)
            raise
    return directory, link


def _close_lease(directory):
    try:
        directory.cleanup()
    except OSError:
        _log.warning("Could not remove lease folder %s", directory.name, exc_info=True)


@asynccontextmanager
async def leased_original(session_id):
    # The lock and the filesystem calls can block, so they run off the event loop.
    directory, link = await run_in_threadpool(_open_lease, session_id)
    try:
        yield link
    finally:
        # Shielded because a cancelled request (the app dropped the connection) is cancelled
        # again at every await. A failed cleanup is left for the startup sweep and must not
        # hide the answer or the real error.
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(_close_lease, directory)


def delete_original(session_id):
    with _lock:
        folder = _folder(session_id)
        for path in folder.glob("original.*"):
            _remove_file(path)
        try:
            folder.rmdir()
        except OSError:
            pass


@router.post("/{session_id}/transcribe")
def transcribe_original(session_id: int):
    from backend import jobqueue, visual_export
    with _lock:
        session = _check_source(session_id)
        source = _original(session_id)
        folder = config.APP_DATA / "studio-transcripts"
        folder.mkdir(exist_ok=True)
        path = folder / (str(session_id) + source.suffix)
        url = "file://" + path.as_posix()
        previous = db.find_by_url(url)
        if previous and previous["status"] == "error" and not jobqueue.has_live_job(previous["id"]):
            # Every failed attempt marks the transcript as failed, even one the queue retries.
            # Only once its job is finished can it never succeed, so a new job replaces it.
            # Deleting it also removes the Studio copy, which is linked again below.
            visual_export.delete_visuals(previous["id"])
            db.delete_transcript(previous["id"])
            previous = None
        if previous:
            return {"id": previous["id"], "status": previous["status"], "duplicate": True}
        title = session["title"]
        tid = db.create_transcript(url=url, title=title)
        try:
            # The row names the copy before the copy exists, so the startup sweep never
            # takes a copy that is being made for one nothing uses.
            db.set_source_path(tid, str(path))
            if not path.exists():
                _link_or_copy(source, path)
            jobqueue.enqueue("transcribe.file", {"transcript_id": tid, "path": str(path), "title": title})
        except Exception:
            # Deleting the row also removes the copy.
            db.delete_transcript(tid)
            raise
        return {"id": tid, "status": "pending", "duplicate": False}


def release_transcript_source(path):
    # Deleting a transcript may only remove Studio's own numbered copies in studio-transcripts.
    # Files the user dropped in live elsewhere and are theirs, so they stay on disk.
    if path:
        path = Path(path)
        if path.parent == config.APP_DATA / "studio-transcripts" and path.stem.isdigit() and path.suffix in _MEDIA_MIME_TYPES:
            _remove_file(path)


def _path_key(path):
    # Windows compares paths without case, and a stored path can differ in case from a listed one.
    return os.path.normcase(os.path.normpath(str(path)))


def sweep_leftovers():
    """Remove files that crashed or hard-killed runs left behind. Startup only.

    Leases and `.upload` partials are in use while requests run, and the engine is
    killed without cleanup when the app closes, so nothing else ever removes them.
    Every removal is best effort.
    """
    from backend import studio

    cutoff = time.time() - _LEFTOVER_AGE

    def stale(path):
        try:
            return path.stat().st_mtime < cutoff
        except OSError:
            return False

    # Read before the ids, so a session created in between counts as newer than issued.
    issued = studio.highest_issued_session_id()
    ids = studio.session_ids()

    def deleted(name):
        # Ids are never reused, so one up to the highest ever issued that has no row belongs
        # to a deleted session. A reset database has issued none, so it removes nothing.
        return name.isdigit() and int(name) not in ids and int(name) <= issued

    for path in config.APP_DATA.glob(_LEASE_PREFIX + "*"):
        # The folder's own time counts: the link inside carries the original's older time.
        if stale(path):
            _remove_tree(path)

    originals = config.APP_DATA / "studio-originals"
    if originals.is_dir():
        for folder in originals.iterdir():
            if not folder.is_dir():
                continue
            if deleted(folder.name):
                _remove_tree(folder)
                continue
            for partial in folder.glob("*.upload"):
                if stale(partial):
                    _remove_file(partial)

    copies = config.APP_DATA / "studio-transcripts"
    if copies.is_dir():
        # Listed before the database is read: a copy is linked only after its row names it,
        # so every listed copy that a transcript still uses is in the set read next.
        listed = [copy for copy in copies.iterdir() if copy.is_file()]
        referenced = {_path_key(path) for path in db.get_all_source_paths()}
        for copy in listed:
            if _path_key(copy) not in referenced:
                _remove_file(copy)

    for path in Path(tempfile.gettempdir()).glob("whisker-media-*"):
        if path.is_file() and stale(path):
            _remove_file(path)
