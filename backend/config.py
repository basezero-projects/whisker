"""Central config for paths and runtime settings."""
import os
import sys
from pathlib import Path

# Silence HuggingFace Hub noise BEFORE any hf-importing library loads.
# - Symlinks warning: Windows without Developer Mode can't symlink; HF's
#   fallback-to-copy "degraded version" nag is not actionable.
# - Telemetry + progress bars: keep the uvicorn log stream clean.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

APP_NAME = "whisker"
_LEGACY_APP_NAME = "syvr-transcribe"  # pre-0.12.0; migrate once if present


def _default_data_parent() -> Path:
    if os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"])
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path.home() / ".local" / "share"


# App data dir: %APPDATA%\whisker on Windows, ~/Library/Application Support/whisker
# on macOS, ~/.local/share/whisker on Linux (overridable via WHISKER_DATA_DIR).
if os.environ.get("WHISKER_DATA_DIR"):
    APP_DATA = Path(os.environ["WHISKER_DATA_DIR"])
    _LEGACY_APP_DATA = APP_DATA.parent / _LEGACY_APP_NAME
else:
    _parent = _default_data_parent()
    APP_DATA = _parent / APP_NAME
    _LEGACY_APP_DATA = _parent / _LEGACY_APP_NAME

# One-time rename: if legacy data exists and new doesn't, move it.
if _LEGACY_APP_DATA.exists() and not APP_DATA.exists():
    _LEGACY_APP_DATA.rename(APP_DATA)

APP_DATA.mkdir(parents=True, exist_ok=True)

DB_PATH = APP_DATA / "transcripts.db"

# SQLAlchemy URL. Defaults to the existing SQLite file; overridable for tests
# or for future self-host/hosted deploys (postgresql://...).
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    f"sqlite:///{DB_PATH.as_posix()}",
)

MODEL_CACHE = APP_DATA / "models"
AUDIO_CACHE = APP_DATA / "audio"
VISUAL_CACHE = APP_DATA / "visuals"
MODEL_CACHE.mkdir(exist_ok=True)
AUDIO_CACHE.mkdir(exist_ok=True)
VISUAL_CACHE.mkdir(exist_ok=True)

# Blob store URL. Defaults to the existing local audio cache dir.
BLOB_URL = os.environ.get(
    "BLOB_URL",
    f"file:///{AUDIO_CACHE.as_posix()}",
)

# Whisper
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "large-v3")
WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", "cuda")
WHISPER_COMPUTE = os.environ.get("WHISPER_COMPUTE", "float16")

# Server
HOST = "127.0.0.1"
PORT = int(os.environ.get("WHISKER_PORT", os.environ.get("SYVR_TRANSCRIBE_PORT", "8765")))
