"""Transcription models, hardware selection and saved user preferences."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Optional

from backend import config


_SETTINGS_PATH = config.APP_DATA / "settings.json"


NANO = "cohere-transcribe-2.0-nano"
COHERE_MODELS = {
    NANO: {
        "label": "Cohere Transcribe 2 Nano", "size_gb": 0.9, "metal_compute": "bfloat16",
        "note": "Supports English and 13 other languages. Choose Whisper for more languages or CPU use.",
        "repo": "mlx-community/cohere-transcribe-2.0-nano-bf16",
        "revision": "c1deba980735741aa1bbfc82dd915a97aeb04154",
    },
    "cohere-transcribe-2.0": {
        "label": "Cohere Transcribe 2", "size_gb": 2.6, "metal_compute": "8bit",
        "note": "Larger model for 14 languages. Choose Whisper for other languages or CPU use.",
        "repo": "mlx-community/cohere-transcribe-2.0-8bit",
        "revision": "062c60e1cbad7fdb2591235b569fb8ba6b709f8b",
    },
}

WHISPER_MODELS = [
    {"id": "large-v3-turbo", "label": "Whisper Turbo", "size_gb": 1.6, "en_only": False, "note": "Fast multilingual transcription on GPU or CPU."},
    {"id": "large-v3", "label": "Whisper Large v3", "size_gb": 3.1, "en_only": False, "note": "Larger multilingual model for challenging audio."},
    {"id": "distil-large-v3", "label": "Distil Large v3", "size_gb": 1.5, "en_only": True, "note": "Compact model trained for English speech."},
    {"id": "medium.en", "label": "Medium", "size_gb": 1.5, "en_only": True, "note": "English transcription with lower memory use than Large v3."},
    {"id": "small.en", "label": "Small", "size_gb": 0.5, "en_only": True, "note": "Lightweight English model for slower machines."},
]

COMPUTE_CATALOG = [
    {"id": "float16", "label": "Float16", "note": "Uses 16-bit floating point on the GPU."},
    {"id": "int8_float16", "label": "Int8 + Float16", "note": "Uses less GPU memory than Float16."},
    {"id": "int8", "label": "Int8", "note": "Uses 8-bit weights to reduce memory use."},
]


def auto_device() -> str:
    import ctranslate2

    if sys.platform == "darwin":
        count = getattr(ctranslate2, "get_mps_device_count", None)
        return "mps" if count and count() > 0 else "cpu"
    return "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"


@cache
def has_mlx() -> bool:
    if sys.platform != "darwin" or auto_device() != "mps":
        return False
    try:
        import mlx.core as mx
    except (ImportError, OSError) as exc:
        logging.getLogger(__name__).warning("MLX unavailable on this Mac: %s", exc, exc_info=True)
        return False
    return mx.metal.is_available()


def model_catalog() -> list[dict]:
    if not has_mlx():
        return WHISPER_MODELS
    return [
        {"id": key, "en_only": False, **{k: v for k, v in spec.items() if k not in ("repo", "revision")}}
        for key, spec in COHERE_MODELS.items()
    ] + WHISPER_MODELS


@dataclass
class Settings:
    model: str = "large-v3-turbo"
    device: str = "auto"
    compute: str = "int8_float16" # "float16" | "int8_float16" | "int8"

    @classmethod
    def load(cls) -> "Settings":
        if not _SETTINGS_PATH.exists():
            device = os.environ.get("WHISPER_DEVICE") or cls.device
            default = NANO if device in ("auto", "mps") and has_mlx() else cls.model
            return cls(
                model=os.environ.get("WHISPER_MODEL") or default,
                device=device,
                compute=os.environ.get("WHISPER_COMPUTE") or cls.compute,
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


def resolve_device(settings: Settings) -> str:
    return auto_device() if settings.device == "auto" else settings.device


def resolve_compute(settings: Settings, device: str) -> str:
    if settings.model in COHERE_MODELS:
        return COHERE_MODELS[settings.model]["metal_compute"]
    # CTranslate2 maps INT8 requests on Apple GPUs to float16 internally.
    if device == "mps":
        return "float16"
    if device == "cpu":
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
