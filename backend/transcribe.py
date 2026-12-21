"""Pipeline: URL -> audio -> transcript."""
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse


_DLL_DIR_HANDLES = []
_CUDA_DLL_HANDLES = []


def _register_cuda_dll_dirs() -> None:
    """Point ctranslate2 at bundled nvidia CUDA DLLs.

    Must run before `from faster_whisper import WhisperModel`. In dev, the
    nvidia wheels live under the venv's site-packages. In the PyInstaller
    sidecar, they are extracted under `sys._MEIPASS/nvidia/...`.
    """
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return
    roots = [
        Path(sys.prefix) / "Lib" / "site-packages" / "nvidia",
    ]
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        roots.append(Path(mei) / "nvidia")

    seen: set[Path] = set()
    dll_dirs: list[Path] = []
    for root in roots:
        for pkg in ("cublas", "cudnn"):
            for subdir in ("bin", "lib"):
                dll_dir = root / pkg / subdir
                if not dll_dir.exists() or dll_dir in seen:
                    continue
                seen.add(dll_dir)
                dll_dirs.append(dll_dir)
                os.environ["PATH"] = f"{dll_dir}{os.pathsep}{os.environ.get('PATH', '')}"
                try:
                    _DLL_DIR_HANDLES.append(os.add_dll_directory(str(dll_dir)))
                except (OSError, FileNotFoundError):
                    pass
    try:
        import ctypes
        for dll_dir in dll_dirs:
            for name in (
                "cublasLt64_12.dll",
                "cublas64_12.dll",
                "cudnn64_9.dll",
            ):
                dll = dll_dir / name
                if dll.exists():
                    _CUDA_DLL_HANDLES.append(ctypes.WinDLL(str(dll)))
    except Exception:
        pass


_register_cuda_dll_dirs()

from backend import config, settings as settings_mod

import threading

_model: Any = None
_model_signature: Optional[tuple[str, str, str]] = None  # (model, device, compute)
# Serialize calls to get_model(): both the lifespan preload thread and the
# transcription worker thread can hit this concurrently. faster-whisper's
# WhisperModel constructor is NOT thread-safe and concurrent calls deadlock
# during the ctranslate2 GPU init step. The lock means a second caller waits
# for the first to finish loading, then reuses the cached _model.
_model_lock = threading.Lock()

# Public load-state surface read by /api/model-status so the UI can show a
# "Loading transcription model..." banner during the first-launch download.
# State transitions: idle -> loading -> ready (or error).
_load_state: dict = {
    "state": "idle",       # idle | loading | ready | error
    "model": None,         # str: model name being loaded / loaded
    "device": None,        # str: mps | cuda | cpu
    "started_at": None,    # float: time.time() when loading began
    "ready_at": None,      # float: time.time() when load finished
    "error": None,         # str | None
}


def get_load_state() -> dict:
    """Return a shallow copy of the load-state dict (snapshot for /api/model-status)."""
    return dict(_load_state)


def get_model() -> Any:
    """Return the loaded transcription model, reloading if user settings changed.

    Holds _model_lock for the duration of the construct call so concurrent
    callers (lifespan preload thread + worker thread) serialize: the first
    one in does the download/load, every other caller blocks then reuses
    the now-cached _model. Without the lock, faster-whisper's underlying
    ctranslate2 init step deadlocks on concurrent loads.
    """
    global _model, _model_signature
    s = settings_mod.current()
    device = settings_mod.resolve_device(s)
    compute = settings_mod.resolve_compute(s, device)
    sig = (s.model, device, compute)
    with _model_lock:
        if _model is not None and _model_signature == sig:
            return _model
        _load_state.update({
            "state": "loading",
            "model": s.model,
            "device": device,
            "started_at": time.time(),
            "ready_at": None,
            "error": None,
        })
        try:
            if s.model in settings_mod.COHERE_MODELS:
                from backend.cohere_asr import CohereModel

                if device != "mps" or not settings_mod.has_mlx():
                    raise RuntimeError("Transcribe 2 needs an Apple GPU with MLX. Choose Whisper in Settings.")
                _model = CohereModel(settings_mod.COHERE_MODELS[s.model], config.MODEL_CACHE)
            else:
                from faster_whisper import WhisperModel

                _model = WhisperModel(
                    s.model, device=device, compute_type=compute,
                    download_root=str(config.MODEL_CACHE),
                )
        except Exception as e:
            _load_state.update({"state": "error", "error": str(e)})
            raise
        _model_signature = sig
        _load_state.update({"state": "ready", "ready_at": time.time()})
        return _model


def invalidate_model() -> None:
    """Drop the cached model so the next transcribe reloads with new settings."""
    global _model, _model_signature
    with _model_lock:
        _model = None
        _model_signature = None
        _load_state.update({
            "state": "idle", "model": None, "device": None,
            "started_at": None, "ready_at": None, "error": None,
        })


def _engine_command(*args: str) -> list[str]:
    """Command for spawning a helper engine process.

    In dev this is `python -m backend.cli ...`; in the installed PyInstaller
    sidecar, `sys.executable` is `whisker-engine.exe` and accepts the same Typer
    subcommands directly.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, "-m", "backend.cli", *args]


def _set_parent_load_state(
    state: str,
    model: str | None = None,
    device: str | None = None,
    error: str | None = None,
):
    now = time.time()
    patch = {"state": state, "error": error}
    if model is not None:
        patch["model"] = model
    if device is not None:
        patch["device"] = device
    if state == "loading":
        patch["started_at"] = now
        patch["ready_at"] = None
    elif state == "ready":
        patch["ready_at"] = now
    _load_state.update(patch)


def _run_engine_worker(
    args: list[str],
    *,
    progress_cb: Optional[Callable[[str], None]] = None,
    transcript_id: Optional[int] = None,
    timeout: Optional[int] = None,
) -> list[str]:
    """Run a child engine process and consume JSON progress events.

    The child process is the isolation boundary for native GPU inference.
    Its native GPU init can hold the GIL without starving uvicorn in the parent.
    """
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    cwd = (
        str(config.APP_DATA)
        if getattr(sys, "frozen", False)
        else str(Path(__file__).resolve().parents[1])
    )
    popen_kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    proc = subprocess.Popen(
        _engine_command(*args, "--parent-pid", str(os.getpid())),
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        **popen_kwargs,
    )
    output: list[str] = []
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            line = line.rstrip()
            output.append(line)
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            ev_name = event.get("event")
            if ev_name == "phase" and progress_cb:
                phase = str(event.get("phase") or "")
                progress_cb(phase)
                if phase == "loading model":
                    s = settings_mod.current()
                    _set_parent_load_state(
                        "loading",
                        model=s.model,
                        device=settings_mod.resolve_device(s),
                    )
                elif phase == "transcribing":
                    s = settings_mod.current()
                    _set_parent_load_state(
                        "ready",
                        model=s.model,
                        device=settings_mod.resolve_device(s),
                    )
            elif ev_name == "load_state":
                _set_parent_load_state(
                    str(event.get("state") or "idle"),
                    model=event.get("model"),
                    device=event.get("device"),
                    error=event.get("error"),
                )
            elif ev_name == "progress" and transcript_id is not None:
                raw_pct = event.get("pct")
                if isinstance(raw_pct, (int, float)):
                    from backend import db
                    try:
                        db.set_progress(transcript_id, max(0.0, min(1.0, float(raw_pct))))
                    except Exception:
                        pass
        code = proc.wait(timeout=timeout)
    except Exception:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        raise
    if code != 0:
        joined = "\n".join(output[-80:])
        raise RuntimeError(f"engine worker exited {code}: {joined[-4000:]}")
    return output


def warm_model_in_worker() -> None:
    """Load the active transcription model in a child process.

    Used by /api/model-preload so the parent FastAPI process remains responsive
    while ctranslate2 initializes the GPU.
    """
    s = settings_mod.current()
    _set_parent_load_state("loading", model=s.model, device=settings_mod.resolve_device(s))
    try:
        _run_engine_worker(["model-warm-worker"])
        _set_parent_load_state("ready", model=s.model, device=settings_mod.resolve_device(s))
    except Exception as e:
        _set_parent_load_state(
            "error",
            model=s.model,
            device=settings_mod.resolve_device(s),
            error=str(e),
        )
        raise


def _ydl_base_opts(out_template: Path) -> dict:
    """Common YoutubeDL options for audio download.

    Calls yt-dlp in-process (not subprocess) — uvicorn under npm/concurrently/Tauri
    can't reliably spawn child python.exe on Windows (STATUS_DLL_INIT_FAILED with
    empty stderr), and there's no benefit to the extra interpreter anyway.
    """
    return {
        "format": "bestaudio/best",
        "noplaylist": True,
        # Disable FixupM4a — it invokes ffmpeg on the downloaded file, which on
        # Windows with absolute paths under %APPDATA% fails with "Error opening
        # input files". faster-whisper/PyAV reads raw M4A fine.
        "fixup": "never",
        # YouTube (as of yt-dlp 2026.x) needs a JS runtime to solve the n-sig
        # cipher; default is deno-only, we have node on PATH.
        "js_runtimes": {"node": {}},
        "outtmpl": str(out_template),
        "quiet": True,
        "no_warnings": True,
    }


def _needs_cookie_fallback(url: str, error: str) -> bool:
    """Return whether an anonymous yt-dlp failure merits a cookie retry.

    Browser/file cookies are ONLY ever sent to YouTube hosts so a hostile
    third-party server cannot trick Whisker into leaking browser cookies by
    echoing YouTube's bot-check phrasing.
    """
    from backend.url_utils import is_youtube_url

    if not is_youtube_url(url):
        return False

    message = error.lower()
    if "sign in to confirm" in message or "confirm you" in message:
        return True
    return "http error 403" in message and "forbidden" in message


def _cookie_fallbacks() -> tuple[Path, list[tuple[str, str]]]:
    cookies_file = config.APP_DATA / "cookies.txt"
    configured = os.environ.get("WHISKER_COOKIES_BROWSER")
    browsers = [configured] if configured else ["chrome", "edge", "firefox", "brave"]
    fallbacks: list[tuple[str, str]] = []
    if cookies_file.exists():
        fallbacks.append(("file", str(cookies_file)))
    fallbacks.extend(("browser", b) for b in browsers)
    return cookies_file, fallbacks


def ydl_extract_with_cookie_fallback(
    url: str,
    build_opts: Callable[[Optional[tuple[str, str]]], dict],
) -> tuple[Optional[dict], list[tuple[Optional[str], str]], Path]:
    """Run yt-dlp extract_info(download=True) with YouTube-only cookie fallback."""
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    cookies_file, fallbacks = _cookie_fallbacks()

    def _try(cookie_source: Optional[tuple[str, str]]) -> dict:
        opts = build_opts(cookie_source)
        if cookie_source:
            kind, value = cookie_source
            if kind == "file":
                opts["cookiefile"] = value
            elif kind == "browser":
                opts["cookiesfrombrowser"] = (value,)
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            return ydl.sanitize_info(info)

    attempts: list[tuple[Optional[str], str]] = []
    meta: Optional[dict] = None
    try:
        meta = _try(None)
    except DownloadError as e:
        msg = str(e)
        attempts.append((None, msg))
        if _needs_cookie_fallback(url, msg):
            for source in fallbacks:
                try:
                    meta = _try(source)
                    break
                except DownloadError as e2:
                    label = (
                        f"file:{Path(source[1]).name}" if source[0] == "file" else source[1]
                    )
                    attempts.append((label, str(e2)))
    return meta, attempts, cookies_file


def download_audio(
    url: str,
    progress_cb: Optional[Callable[[str], None]] = None,
    transcript_id: Optional[int] = None,
) -> tuple[Path, str]:
    """Download best audio and return (path, title). Raises on failure.

    When `transcript_id` is provided, names the file `audio_{tid}.%(ext)s` so
    the cache is stable + retrievable for the inline audio player. Otherwise
    uses a UUID (ephemeral)."""
    if transcript_id is not None:
        out_template = config.AUDIO_CACHE / f"audio_{transcript_id}.%(ext)s"
    else:
        out_template = config.AUDIO_CACHE / f"{uuid.uuid4().hex}.%(ext)s"
    if progress_cb:
        progress_cb("downloading")

    meta, attempts, cookies_file = ydl_extract_with_cookie_fallback(
        url, lambda _src: _ydl_base_opts(out_template)
    )

    if meta is None:
        parts = [
            f"[{b or 'no-cookies'}] {e[:400]}" for b, e in attempts
        ]
        hint = (
            f"  HINT: export a YouTube cookies.txt (e.g. using the 'Get cookies.txt LOCALLY' "
            f"browser extension) and save it to: {cookies_file}"
            if not cookies_file.exists()
            else ""
        )
        raise RuntimeError("yt-dlp failed. " + "  |  ".join(parts)[:3500] + hint)

    # yt-dlp reports the final on-disk path in `_filename` (or `requested_downloads[0].filepath`
    # for multi-format merges). Fall back to the template with the reported `ext` if missing.
    filename = meta.get("_filename") or (
        (meta.get("requested_downloads") or [{}])[0].get("filepath")
    )
    if filename:
        audio_path = Path(filename)
    else:
        audio_path = Path(str(out_template).replace("%(ext)s", meta.get("ext", "m4a")))
    return audio_path, _pick_title(meta, url)


# Trailing markers yt-dlp leaves on truncated titles. Includes both the single
# U+2026 HORIZONTAL ELLIPSIS and the legacy three-dot form.
_TRUNCATION_SUFFIXES = ("...", "…", "..")


def _is_truncated(s: Optional[str]) -> bool:
    if not s:
        return True
    return s.rstrip().endswith(_TRUNCATION_SUFFIXES)


def _pick_title(meta: dict, url: str) -> str:
    """Prefer a longer, non-truncated title when yt-dlp cuts the `title` field.

    Some extractors (notably short-form video sites) return a shortened `title`
    ending in `...` or `…`. When that happens, try `fulltitle` — and if that's
    also truncated or missing, fall back to the first line of `description`
    clipped to ~120 chars. Keep the original if it ends normally."""
    title = (meta.get("title") or "").rstrip()
    if title and not _is_truncated(title):
        return title

    fulltitle = (meta.get("fulltitle") or "").rstrip()
    if fulltitle and not _is_truncated(fulltitle) and len(fulltitle) > len(title):
        return fulltitle

    description = (meta.get("description") or "").strip()
    if description:
        first_line = description.splitlines()[0].strip()
        if first_line:
            clipped = first_line[:120].rstrip()
            if clipped and (not title or len(clipped) > len(title)):
                return clipped

    return title or url


def _transcribe_file_in_process(
    audio_path: Path,
    progress_cb: Optional[Callable[[str], None]] = None,
    transcript_id: Optional[int] = None,
    pct_cb: Optional[Callable[[float], None]] = None,
) -> dict:
    """Transcribe an audio file. Returns {text, segments, duration}.

    When `transcript_id` or `pct_cb` is provided, emits throttled per-segment
    progress (0.0-1.0, at least 1% delta or 0.5s elapsed) so the UI can render
    a real percentage bar instead of an indeterminate shimmer."""
    from backend import db
    from backend.vocab import INITIAL_PROMPT, apply_corrections
    # Surface the cold-start phase separately so the UI can explain the multi-minute
    # first-run delay when large-v3 weights are downloading.
    model_was_loaded = _model is not None
    if progress_cb and not model_was_loaded:
        progress_cb("loading model")
    model = get_model()
    if progress_cb:
        progress_cb("transcribing")
    from backend.cohere_asr import CohereModel

    streaming = isinstance(model, CohereModel)
    if streaming:
        segments_iter, info = model.transcribe(audio_path)
    else:
        segments_iter, info = model.transcribe(
            str(audio_path), beam_size=5, vad_filter=True,
            # Carrying the previous window into the padded tail can repeat text.
            condition_on_previous_text=False, initial_prompt=INITIAL_PROMPT,
        )
    segments = []
    text_parts = []
    total = info.duration or 0.0
    # For streaming audio, container metadata is only a progress estimate.
    limit = None if streaming or total <= 0 else total
    last_pct = -1.0
    last_emit_at = 0.0
    for seg in segments_iter:
        # Whisper can emit more timestamps in the padding of its last window.
        if limit is not None and seg.start >= limit:
            continue
        corrected = apply_corrections(seg.text)
        end = min(seg.end, limit) if limit is not None else seg.end
        segments.append({"start": seg.start, "end": end, "text": corrected})
        text_parts.append(corrected)
        if (transcript_id is not None or pct_cb is not None) and total > 0:
            pct = max(0.0, min(1.0, end / total))
            now = time.monotonic()
            should_emit = (
                last_pct < 0.0
                or (pct - last_pct) >= 0.01
                or (now - last_emit_at) >= 0.5
                or (pct >= 1.0 and last_pct < 1.0)
            )
            if should_emit:
                last_pct = pct
                last_emit_at = now
                if pct_cb is not None:
                    try:
                        pct_cb(pct)
                    except Exception:
                        pass
                if transcript_id is not None:
                    try:
                        db.set_progress(transcript_id, pct)
                    except Exception:
                        # progress reporting must never break the transcription pipeline
                        pass
    if transcript_id is not None:
        try:
            db.set_progress(transcript_id, None)
        except Exception:
            pass
    return {
        "text": "".join(text_parts).strip(),
        "segments": segments,
        "duration": info.duration,
    }


def transcribe_file(
    audio_path: Path,
    progress_cb: Optional[Callable[[str], None]] = None,
    transcript_id: Optional[int] = None,
) -> dict:
    """Transcribe an audio file in a child engine process.

    The parent process must remain responsive while ctranslate2 initializes the GPU.
    Running model loading and transcription in a helper process prevents a
    GIL-holding native extension from starving uvicorn.
    """
    with tempfile.TemporaryDirectory(prefix="whisker-worker-") as tmp:
        out_path = Path(tmp) / "result.json"
        if progress_cb:
            progress_cb("loading model")
        try:
            _run_engine_worker(
                [
                    "transcribe-file-worker",
                    "--input-path",
                    str(audio_path),
                    "--output-path",
                    str(out_path),
                ],
                progress_cb=progress_cb,
                transcript_id=transcript_id,
            )
        finally:
            if transcript_id is not None:
                from backend import db
                try:
                    db.set_progress(transcript_id, None)
                except Exception:
                    pass
        try:
            return json.loads(out_path.read_text(encoding="utf-8"))
        except OSError as e:
            raise RuntimeError(f"engine worker did not write result: {out_path}") from e


def fetch_playlist_items(url: str, limit: int = 500) -> dict:
    """Expand a playlist/channel URL to a list of video entries without downloading.
    Returns {title, uploader, count, items: [{url, title, duration}]}.
    Raises if the URL isn't a playlist/channel or yt-dlp can't extract it."""
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    opts = {
        "extract_flat": True,
        "playlistend": limit,
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }
    try:
        with YoutubeDL(opts) as ydl:
            data = ydl.sanitize_info(ydl.extract_info(url, download=False))
    except DownloadError as e:
        raise RuntimeError(f"yt-dlp failed to expand playlist: {str(e)[:500]}") from e
    entries = data.get("entries") or []
    items = []
    for e in entries:
        if not e:
            continue
        # Flat-playlist extraction returns `url` as the video ID for YouTube; the
        # top-level `webpage_url_domain` or `_type` tells us how to reconstruct.
        eid = e.get("id") or e.get("url")
        if not eid:
            continue
        video_url = e.get("webpage_url") or e.get("url") or str(eid)
        if not str(video_url).startswith("http"):
            # yt-dlp emits bare IDs for some extractors; assume YouTube.
            video_url = f"https://www.youtube.com/watch?v={eid}"
        items.append({
            "url": video_url,
            "title": e.get("title") or "(untitled)",
            "duration": e.get("duration"),
        })
    return {
        "title": data.get("title") or "",
        "uploader": data.get("uploader") or "",
        "count": len(items),
        "items": items,
    }


def run_pipeline(
    url: str,
    progress_cb: Optional[Callable[[str], None]] = None,
    transcript_id: Optional[int] = None,
) -> dict:
    """Full pipeline: download audio -> transcribe. Returns {text, segments,
    duration, title, audio_path}. The audio file is retained on disk so the
    inline player can serve it back — cleanup.sweep_audio_cache() prunes
    orphaned files not referenced by any transcript."""
    audio_path, title = download_audio(url, progress_cb, transcript_id=transcript_id)
    try:
        result = transcribe_file(audio_path, progress_cb, transcript_id=transcript_id)
        result["title"] = title
        result["audio_path"] = str(audio_path)
        return result
    except Exception:
        # If transcription fails, the orphaned audio will be swept on the next
        # cleanup pass (no DB row will reference it).
        try:
            audio_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
