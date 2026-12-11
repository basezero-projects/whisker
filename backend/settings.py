"""User-tunable runtime settings (model, device, compute type).

Stored as JSON at APP_DATA/settings.json so changes survive restarts and can
be read by other processes. Defaults are chosen to work on the widest range
of hardware: turbo (half the VRAM of large-v3, 3-4x faster, near-identical
English WER) with int8_float16 quantization.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from backend import config


_SETTINGS_PATH = config.APP_DATA / "settings.json"


# Model catalog surfaced to the UI. `size` is approximate VRAM at float16 —
# int8 quantization roughly halves that. `en_only` models skip non-English
# languages but are faster and slightly more accurate on English.
MODEL_CATALOG = [
    {"id": "large-v3-turbo", "label": "Turbo (recommended)",      "size_gb": 3.0, "en_only": False, "note": "Near-large-v3 accuracy, 3-4x faster"},
    {"id": "large-v3",       "label": "Large v3 (highest quality)", "size_gb": 6.0, "en_only": False, "note": "Slowest but best on hard audio / non-English"},
    {"id": "distil-large-v3", "label": "Distil Large v3 (English)", "size_gb": 3.0, "en_only": True,  "note": "English-only, matches turbo speed"},
    {"id": "medium.en",      "label": "Medium (English)",          "size_gb": 3.0, "en_only": True,  "note": "Noticeably worse on complex audio"},
    {"id": "small.en",       "label": "Small (English, runs on CPU)", "size_gb": 1.0, "en_only": True,  "note": "For machines without a CUDA GPU"},
]

COMPUTE_CATALOG = [
    {"id": "float16",        "label": "Float16 (highest quality)",  "note": "Full precision — GPUs only"},
    {"id": "int8_float16",   "label": "Int8 + Float16 (balanced)",  "note": "Imperceptible drop, half the VRAM"},
    {"id": "int8",           "label": "Int8 (smallest footprint)",   "note": "Required for CPU; fine for GPUs too"},
]


@dataclass
class Settings:
    model: str = "large-v3-turbo"
    device: str = "auto"          # "auto" | "cuda" | "cpu"
    compute: str = "int8_float16" # "float16" | "int8_float16" | "int8"

    @classmethod
    def load(cls) -> "Settings":
        if not _SETTINGS_PATH.exists():
            # Migration: if legacy env vars are set, honor them on first run.
            return cls(
                model=config.WHISPER_MODEL if config.WHISPER_MODEL != "large-v3" else cls.model,
                device=config.WHISPER_DEVICE if config.WHISPER_DEVICE != "cuda" else "auto",
                compute=config.WHISPER_COMPUTE,
            )
        try:
            data = json.loads(_SETTINGS_PATH.read_text())
            return cls(
                model=data.get("model", cls.model),
                device=data.get("device", cls.device),
                compute=data.get("compute", cls.compute),
            )
        except (OSError, json.JSONDecodeError):
            return cls()

    def save(self) -> None:
        _SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self), indent=2)
        stage: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix="settings-",
                suffix=".tmp",
                dir=_SETTINGS_PATH.parent,
                delete=False,
            ) as out:
                stage = Path(out.name)
                out.write(payload)
                out.flush()
                os.fsync(out.fileno())
            stage.replace(_SETTINGS_PATH)
        finally:
            if stage is not None:
                stage.unlink(missing_ok=True)


def has_cuda() -> bool:
    """Detect CUDA without importing torch (keeps cold-start fast).
    We look for the bundled nvidia-cublas/cudnn wheels; if they're present
    the venv was set up for GPU. A missing GPU at runtime will still throw
    on model load, but that's rare on a machine where the wheels exist."""
    try:
        import ctranslate2  # type: ignore
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def resolve_device(settings: Settings) -> str:
    if settings.device == "auto":
        return "cuda" if has_cuda() else "cpu"
    return settings.device


def resolve_compute(settings: Settings) -> str:
    """float16 is only valid on CUDA; if we end up on CPU, fall back to int8."""
    device = resolve_device(settings)
    if device == "cpu" and settings.compute in ("float16", "int8_float16"):
        return "int8"
    return settings.compute


_current: Optional[Settings] = None


def current() -> Settings:
    global _current
    if _current is None:
        _current = Settings.load()
    return _current


def update(new: Settings) -> Settings:
    """Persist and return the updated settings. Caller is responsible for
    invalidating any cached model that depends on them."""
    global _current
    new.save()
    _current = new
    return new
