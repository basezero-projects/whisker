import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch, tmp_db):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from backend import main
    monkeypatch.setattr(main.credentials, "load_gemini_api_key", lambda: None)

    return TestClient(
        main.app,
        base_url="http://127.0.0.1:8765",
        client=("127.0.0.1", 50_000),
    )


def test_media_status_reports_environment_key(client, monkeypatch):
    assert client.get("/api/media/status").json() == {"configured": False}

    monkeypatch.setenv("GEMINI_API_KEY", "configured-key")
    assert client.get("/api/media/status").json() == {"configured": True}


def test_media_key_can_be_saved_and_deleted_without_being_returned(client, monkeypatch):
    from backend import main

    state = {"value": None}
    monkeypatch.setattr(main.credentials, "save_gemini_api_key", lambda value: state.update(value=value))
    monkeypatch.setattr(main.credentials, "load_gemini_api_key", lambda: state["value"])
    monkeypatch.setattr(main.credentials, "delete_gemini_api_key", lambda: state.update(value=None))

    saved = client.put("/api/media/key", json={"api_key": "saved-secret"})
    assert saved.status_code == 200
    assert saved.json() == {"configured": True}
    assert "saved-secret" not in saved.text
    assert client.get("/api/media/status").json() == {"configured": True}

    deleted = client.delete("/api/media/key")
    assert deleted.status_code == 204
    assert client.get("/api/media/status").json() == {"configured": False}


def test_ask_media_uses_saved_key_before_environment(client, monkeypatch):
    from backend import main

    captured = {}

    async def fake_ask_media(*, media, question, api_key):
        captured["api_key"] = api_key
        return {"answer": "Answer", "timestamps": []}

    monkeypatch.setattr(main.credentials, "load_gemini_api_key", lambda: "saved-key")
    monkeypatch.setenv("GEMINI_API_KEY", "environment-key")
    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)
    response = client.post(
        "/api/media/ask",
        data={"url": "https://youtu.be/dQw4w9WgXcQ", "question": "What happens?"},
    )

    assert response.status_code == 200
    assert captured["api_key"] == "saved-key"


def test_ask_media_accepts_youtube_url(client, monkeypatch):
    from backend import main

    captured = {}

    async def fake_ask_media(*, media, question, api_key):
        captured.update(media=media, question=question, api_key=api_key)
        return {"answer": "The intro ends here.", "timestamps": [{"seconds": 12, "label": "Intro ends"}]}

    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)
    response = client.post(
        "/api/media/ask",
        data={
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "question": "  When does the intro end?  ",
            "api_key": "request-key",
        },
    )

    assert response.status_code == 200
    assert response.json()["timestamps"][0]["seconds"] == 12
    assert captured == {
        "media": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "question": "When does the intro end?",
        "api_key": "request-key",
    }


def test_ask_media_uses_environment_key(client, monkeypatch):
    from backend import main

    captured = {}

    async def fake_ask_media(*, media, question, api_key):
        captured["api_key"] = api_key
        return {"answer": "Answer", "timestamps": []}

    monkeypatch.setenv("GEMINI_API_KEY", "environment-key")
    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)

    response = client.post(
        "/api/media/ask",
        data={"url": "https://youtu.be/dQw4w9WgXcQ", "question": "What happens?"},
    )

    assert response.status_code == 200
    assert captured["api_key"] == "environment-key"


def test_ask_media_upload_is_deleted_after_request(client, monkeypatch):
    from backend import main

    captured_path = None

    async def fake_ask_media(*, media, question, api_key):
        nonlocal captured_path
        captured_path = Path(media)
        assert captured_path.exists()
        assert captured_path.read_bytes() == b"fake audio"
        return {"answer": "Music starts immediately.", "timestamps": []}

    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)
    response = client.post(
        "/api/media/ask",
        data={"question": "When does the music start?", "api_key": "request-key"},
        files={"file": ("clip.mp3", b"fake audio", "audio/mpeg")},
    )

    assert response.status_code == 200
    assert captured_path is not None
    assert not captured_path.exists()


def test_ask_media_upload_is_deleted_after_provider_error(client, monkeypatch):
    from backend import main

    captured_path = None

    async def fake_ask_media(*, media, question, api_key):
        nonlocal captured_path
        captured_path = Path(media)
        raise main.gemini_media.GeminiMediaError("Gemini could not process this media", 500)

    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)
    response = client.post(
        "/api/media/ask",
        data={"question": "What happens?", "api_key": "request-key"},
        files={"file": ("clip.mp3", b"fake audio", "audio/mpeg")},
    )

    assert response.status_code == 502
    assert captured_path is not None
    assert not captured_path.exists()


@pytest.mark.asyncio
async def test_partial_upload_is_deleted_when_request_is_cancelled(tmp_db, tmp_path, monkeypatch):
    from backend import main

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    original_named_tempfile = main.tempfile.NamedTemporaryFile
    monkeypatch.setattr(
        main.tempfile,
        "NamedTemporaryFile",
        lambda **kwargs: original_named_tempfile(dir=uploads, **kwargs),
    )

    class CancellingUpload:
        filename = "clip.mp3"

        def __init__(self):
            self.reads = 0
            self.closed = False

        async def read(self, size):
            self.reads += 1
            if self.reads == 1:
                return b"partial"
            raise asyncio.CancelledError()

        async def close(self):
            self.closed = True

    upload = CancellingUpload()
    with pytest.raises(asyncio.CancelledError):
        await main._save_media_upload(upload)

    assert upload.closed
    assert list(uploads.iterdir()) == []


def test_upload_error_survives_a_temp_file_that_cannot_be_removed(client, tmp_path, monkeypatch):
    from backend import main

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    original_named_tempfile = main.tempfile.NamedTemporaryFile
    monkeypatch.setattr(
        main.tempfile,
        "NamedTemporaryFile",
        lambda **kwargs: original_named_tempfile(dir=uploads, **kwargs),
    )
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name.startswith("whisker-media-"):
            # What Windows says when a scanner still has the file open.
            raise PermissionError(13, "in use", None, 32)
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(main, "_MAX_MEDIA_UPLOAD_BYTES", 4)
    response = client.post(
        "/api/media/ask",
        data={"question": "What happens?", "api_key": "request-key"},
        files={"file": ("clip.mp3", b"too large", "audio/mpeg")},
    )

    assert response.status_code == 413
    assert [path.name.startswith("whisker-media-") for path in uploads.iterdir()] == [True]


@pytest.mark.parametrize(
    ("data", "files", "expected"),
    [
        ({"question": ""}, None, "question is required"),
        ({"question": "What happens?", "api_key": "key"}, None, "provide exactly one"),
        (
            {
                "question": "What happens?",
                "api_key": "key",
                "url": "https://youtu.be/dQw4w9WgXcQ",
            },
            {"file": ("clip.mp3", b"audio", "audio/mpeg")},
            "provide exactly one",
        ),
        (
            {"question": "What happens?", "api_key": "key"},
            {"file": ("notes.txt", b"hello", "text/plain")},
            "unsupported media file",
        ),
    ],
)
def test_ask_media_rejects_invalid_input(client, data, files, expected):
    response = client.post("/api/media/ask", data=data, files=files)

    assert response.status_code == 400
    assert expected in response.json()["detail"]


def test_ask_media_requires_key(client):
    response = client.post(
        "/api/media/ask",
        data={"url": "https://youtu.be/dQw4w9WgXcQ", "question": "What happens?"},
    )

    assert response.status_code == 400
    assert "Gemini API key" in response.json()["detail"]


def test_ask_media_maps_provider_rate_limit(client, monkeypatch):
    from backend import main

    async def fake_ask_media(**kwargs):
        raise main.gemini_media.GeminiMediaError("Gemini's free quota is exhausted", 429)

    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)
    response = client.post(
        "/api/media/ask",
        data={
            "url": "https://youtu.be/dQw4w9WgXcQ",
            "question": "What happens?",
            "api_key": "request-key",
        },
    )

    assert response.status_code == 429
    assert response.json()["detail"] == "Gemini's free quota is exhausted"


def test_media_routes_reject_cross_origin_before_calling_provider(client, monkeypatch):
    from backend import main

    async def should_not_run(**kwargs):
        raise AssertionError("provider should not be called")

    monkeypatch.setattr(main.gemini_media, "ask_media", should_not_run)
    response = client.post(
        "/api/media/ask",
        headers={"Origin": "https://example.com"},
        data={
            "url": "https://youtu.be/dQw4w9WgXcQ",
            "question": "What happens?",
            "api_key": "request-key",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "cross-origin media requests are not allowed"


def test_media_key_rejects_cross_origin_before_saving(client, monkeypatch):
    from backend import main

    def should_not_run(value):
        raise AssertionError("key should not be saved")

    monkeypatch.setattr(main.credentials, "save_gemini_api_key", should_not_run)
    response = client.put(
        "/api/media/key",
        headers={"Origin": "https://example.com"},
        json={"api_key": "request-key"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "cross-origin media requests are not allowed"


def test_media_routes_reject_non_loopback_host(client):
    response = client.get("/api/media/status", headers={"Host": "attacker.example"})

    assert response.status_code == 403


def test_media_routes_reject_remote_client(tmp_db):
    from backend import main

    remote = TestClient(
        main.app,
        base_url="http://127.0.0.1:8765",
        client=("203.0.113.10", 50_000),
    )
    response = remote.get("/api/media/status")

    assert response.status_code == 403
