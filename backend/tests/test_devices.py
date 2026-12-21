"""Device selection and precision used by the model worker and Settings."""
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(
    "platform,mps,cuda,expected",
    [
        ("darwin", 1, 0, "mps"),
        ("darwin", 0, 0, "cpu"),
        ("win32", 0, 1, "cuda"),
        ("linux", 0, 0, "cpu"),
    ],
)
def test_auto_uses_available_device(tmp_db, monkeypatch, platform, mps, cuda, expected):
    import ctranslate2
    from backend import settings

    monkeypatch.setattr(settings, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(ctranslate2, "get_mps_device_count", lambda: mps, raising=False)
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: cuda)
    assert settings.resolve_device(settings.Settings()) == expected
    assert settings.resolve_device(settings.Settings(device="cpu")) == "cpu"


@pytest.mark.parametrize("device,compute,expected", [
    ("mps", "int8_float16", "float16"),
    ("mps", "int8", "float16"),
    ("cpu", "float16", "int8"),
    ("cuda", "int8_float16", "int8_float16"),
])
def test_model_receives_resolved_precision(tmp_db, monkeypatch, device, compute, expected):
    import faster_whisper
    from backend import settings, transcribe

    monkeypatch.setattr(settings, "auto_device", lambda: device)
    monkeypatch.setattr(settings, "_current", settings.Settings(compute=compute))
    monkeypatch.setattr(transcribe, "_model", None)
    monkeypatch.setattr(transcribe, "_model_signature", None)
    monkeypatch.setattr(transcribe, "_load_state", {})
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda model, **kwargs: kwargs)
    loaded = transcribe.get_model()
    assert (loaded["device"], loaded["compute_type"]) == (device, expected)
    assert transcribe.get_load_state()["device"] == device


def test_device_settings_round_trip_and_unavailable_gpu(tmp_db, monkeypatch):
    from fastapi.testclient import TestClient
    from backend import main, settings

    monkeypatch.setattr(settings, "auto_device", lambda: "mps")
    monkeypatch.setattr(settings, "has_mlx", lambda: False)
    client = TestClient(main.app)
    initial = client.get("/api/settings").json()
    assert initial["auto_device"] == initial["resolved_device"] == "mps"
    assert initial["resolved_compute"] == "float16"
    prefs = dict(device="mps", model="large-v3-turbo", compute="int8_float16")
    saved = client.put("/api/settings", json=prefs)
    assert saved.status_code == 200
    assert saved.json()["resolved_compute"] == "float16"
    assert settings.Settings.load() == settings.Settings(**prefs)
    monkeypatch.setattr(settings, "auto_device", lambda: "cpu")
    assert client.put("/api/settings", json=prefs).status_code == 400
    assert client.put("/api/settings", json={**prefs, "device": "cuda"}).status_code == 400
    assert client.put("/api/settings", json={**prefs, "device": "cpu"}).json()["resolved_compute"] == "int8"


def test_segments_cannot_go_past_audio(tmp_db, monkeypatch, tmp_path):
    from backend import transcribe

    segments = [
        SimpleNamespace(start=0, end=1, text="First"),
        SimpleNamespace(start=1, end=9, text=" last"),
        SimpleNamespace(start=9, end=12, text=" extra"),
    ]
    def predict(*args, **kwargs):
        return iter(segments), SimpleNamespace(duration=3.5)

    monkeypatch.setattr(transcribe, "get_model", lambda: SimpleNamespace(transcribe=predict))
    result = transcribe._transcribe_file_in_process(tmp_path / "clip.wav")
    assert result["text"] == "First last"
    assert result["segments"][-1] == {"start": 1, "end": 3.5, "text": " last"}


def test_nano_default_respects_existing_choices(tmp_db, monkeypatch):
    from backend import settings

    monkeypatch.setattr(settings, "has_mlx", lambda: True)
    monkeypatch.delenv("WHISPER_MODEL", raising=False)
    monkeypatch.delenv("WHISPER_DEVICE", raising=False)
    default = settings.Settings.load()
    assert default.model == settings.NANO
    assert settings.resolve_compute(default, "mps") == "bfloat16"

    monkeypatch.setenv("WHISPER_DEVICE", "cpu")
    assert settings.Settings.load().model == "large-v3-turbo"
    monkeypatch.setenv("WHISPER_DEVICE", "auto")
    monkeypatch.setenv("WHISPER_MODEL", "large-v3")
    assert settings.Settings.load().model == "large-v3"
    saved = settings.Settings(model="small.en", device="cpu")
    saved.save()
    assert settings.Settings.load() == saved


def test_cohere_requires_mlx_and_metal(tmp_db, monkeypatch):
    from fastapi.testclient import TestClient
    from backend import main, settings

    client = TestClient(main.app)
    monkeypatch.setattr(settings, "has_mlx", lambda: True)
    monkeypatch.setattr(settings, "auto_device", lambda: "mps")
    prefs = dict(model="cohere-transcribe-2.0", device="auto", compute="int8_float16")
    saved = client.put("/api/settings", json=prefs).json()
    assert saved["resolved_compute"] == "8bit"
    assert saved["resolved_device"] == "mps"
    assert saved["model_catalog"][0]["id"] == settings.NANO
    assert client.put("/api/settings", json={**prefs, "device": "cpu"}).status_code == 400
    monkeypatch.setattr(settings, "has_mlx", lambda: False)
    assert client.put("/api/settings", json=prefs).status_code == 400
    assert not any(m["id"] in settings.COHERE_MODELS for m in settings.model_catalog())
    assert settings.Settings.load() == settings.Settings(**prefs)
