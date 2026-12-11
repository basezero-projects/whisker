"""Central config for paths and runtime settings."""
import os
from pathlib import Path

# Silence HuggingFace Hub noise BEFORE any hf-importing library loads.
# - Symlinks warning: Windows without Developer Mode can't symlink; HF's
#   fallback-to-copy "degraded version" nag is not actionable for us.
# - Telemetry + progress bars: we don't need them in the uvicorn log stream.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

APP_NAME = "whisker"
_LEGACY_APP_NAME = "syvr-transcribe"  # pre-0.12.0; migrate once if present

# App data dir: %APPDATA%\whisker on Windows
if os.name == "nt":
    APP_DATA = Path(os.environ["APPDATA"]) / APP_NAME
    _LEGACY_APP_DATA = Path(os.environ["APPDATA"]) / _LEGACY_APP_NAME
else:
    APP_DATA = Path.home() / ".local" / "share" / APP_NAME
    _LEGACY_APP_DATA = Path.home() / ".local" / "share" / _LEGACY_APP_NAME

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
