"""Background maintenance for the audio cache.

Orphans accumulate when a transcription crashes between yt-dlp's download and
faster-whisper's inference. This module sweeps the audio cache on a schedule to
keep disk usage bounded while preserving all live referenced audio files.
"""
import logging
import os
import time
from pathlib import Path
from typing import Iterable

from backend import config

_log = logging.getLogger(__name__)

# Files older than this get swept when unreferenced.
MAX_AGE_SECONDS = 2 * 60 * 60


def _norm_path(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path.resolve())))


def sweep_audio_cache(max_age_seconds: int = MAX_AGE_SECONDS) -> int:
    """Delete orphaned audio files that no transcript references.

    Referenced audio is kept indefinitely so the inline player can serve it.
    Aborts without deleting anything if referenced keys cannot be resolved.
    """
    from backend import db  # local import; db also imports config
    from backend import blob as blob_module

    try:
        store = blob_module.open_store(config.BLOB_URL)
        keys = db.get_all_blob_keys()
    except Exception:
        _log.warning("Skipping audio cache sweep: could not load referenced blob keys", exc_info=True)
        return 0

    referenced_abs: set[str] = set()
    for key in keys:
        try:
            p = Path(key)
            if p.is_absolute():
                referenced_abs.add(_norm_path(p))
            else:
                referenced_abs.add(_norm_path(Path(store.path_for(key))))
        except Exception:
            # Never continue sweeping with an incomplete referenced set.
            _log.warning("Skipping audio cache sweep: could not resolve blob key %r", key, exc_info=True)
            return 0

    now = time.time()
    deleted = 0
    for path in _iter_files(config.AUDIO_CACHE):
        try:
            if _norm_path(path) in referenced_abs:
                continue
            if now - path.stat().st_mtime > max_age_seconds:
                path.unlink(missing_ok=True)
                deleted += 1
        except OSError:
            continue
    return deleted


def _iter_files(root: Path) -> Iterable[Path]:
    if not root.exists():
        return []
    return (p for p in root.iterdir() if p.is_file())
