"""Background maintenance for the audio cache.

Orphans accumulate when a transcription crashes between yt-dlp's download and
faster-whisper's inference — the normal pipeline deletes the file in its
`finally` block, but a hard crash can skip that. This module sweeps the audio
cache on a schedule to keep disk usage bounded.
"""
import time
from pathlib import Path
from typing import Iterable

from backend import config

# Files older than this get swept. 2 hours is well past the longest realistic
# end-to-end transcription (a 4-hour podcast takes maybe 10 min on the 4090).
MAX_AGE_SECONDS = 2 * 60 * 60


def sweep_audio_cache(max_age_seconds: int = MAX_AGE_SECONDS) -> int:
    """Delete orphaned audio files — files that no transcript references.
    Referenced audio is kept indefinitely so the inline player can serve it.
    Old + unreferenced files (from crashed pipelines) get pruned. Returns count."""
    from backend import db  # local import; db also imports config
    from backend import blob as blob_module

    # Resolve every blob_key (relative or absolute) to an absolute path so we
    # can compare against the raw files sitting in AUDIO_CACHE on disk.
    store = blob_module.open_store(config.BLOB_URL)
    referenced_abs: set[str] = set()
    for key in db.get_all_blob_keys():
        try:
            p = Path(key)
            if p.is_absolute():
                referenced_abs.add(str(p.resolve()))
            else:
                referenced_abs.add(str(Path(store.path_for(key)).resolve()))
        except Exception:
            continue

    now = time.time()
    deleted = 0
    for path in _iter_files(config.AUDIO_CACHE):
        try:
            if str(path.resolve()) in referenced_abs:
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
