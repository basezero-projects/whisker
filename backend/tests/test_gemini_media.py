import json
from pathlib import Path

import httpx
import pytest

from backend import gemini_media


def _answer_payload(answer: str = "The chorus starts here.") -> dict:
    text = json.dumps(
        {
            "answer": answer,
            "timestamps": [{"seconds": 42, "label": "Chorus begins"}],
        }
    )
    return {"steps": [{"content": [{"type": "text", "text": text}]}]}


def _client(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        gemini_media,
        "_make_client",
        lambda: httpx.AsyncClient(transport=transport),
    )


@pytest.mark.asyncio
async def test_youtube_question_returns_structured_answer(monkeypatch):
    request_body = None

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_body
        assert request.url == gemini_media.INTERACTIONS_URL
        assert request.headers["x-goog-api-key"] == "secret-key"
        request_body = json.loads(await request.aread())
        return httpx.Response(200, json=_answer_payload())

    _client(monkeypatch, handler)

    result = await gemini_media.ask_media(
        media="https://youtu.be/dQw4w9WgXcQ?t=42",
        question="When does the chorus begin?",
        api_key="secret-key",
    )

    assert result == {
        "answer": "The chorus starts here.",
        "timestamps": [{"seconds": 42.0, "label": "Chorus begins"}],
    }
    assert request_body["model"] == "gemini-3.5-flash"
    assert request_body["input"][0] == {
        "type": "video",
        "uri": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    }
    assert request_body["response_format"]["mime_type"] == "application/json"
    assert request_body["store"] is False


@pytest.mark.asyncio
async def test_rejects_non_youtube_url_before_network(monkeypatch):
    monkeypatch.setattr(
        gemini_media,
        "_make_client",
        lambda: pytest.fail("network client should not be created"),
    )

    with pytest.raises(gemini_media.GeminiMediaError) as error:
        await gemini_media.ask_media(
            media="https://example.com/video.mp4",
            question="What happens?",
            api_key="secret-key",
        )

    assert error.value.status_code == 400
    assert "YouTube" in str(error.value)


@pytest.mark.asyncio
async def test_local_file_uploads_polls_and_is_deleted(monkeypatch, tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"video-data")
    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if request.url == gemini_media.FILES_UPLOAD_URL:
            return httpx.Response(
                200,
                headers={"x-goog-upload-url": "https://upload.test/session"},
            )
        if str(request.url) == "https://upload.test/session":
            assert await request.aread() == b"video-data"
            return httpx.Response(
                200,
                json={
                    "file": {
                        "name": "files/abc",
                        "uri": "https://files.test/abc",
                        "state": "PROCESSING",
                    }
                },
            )
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "name": "files/abc",
                    "uri": "https://files.test/abc",
                    "state": "ACTIVE",
                },
            )
        if request.url == gemini_media.INTERACTIONS_URL:
            return httpx.Response(200, json=_answer_payload("I found it."))
        if request.method == "DELETE":
            return httpx.Response(200, json={})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    async def no_wait(_seconds):
        return None

    _client(monkeypatch, handler)
    monkeypatch.setattr(gemini_media.asyncio, "sleep", no_wait)

    result = await gemini_media.ask_media(
        media=media,
        question="What happens?",
        api_key="secret-key",
    )

    assert result["answer"] == "I found it."
    assert ("GET", f"{gemini_media.API_ROOT}/v1beta/files/abc") in calls
    assert ("DELETE", f"{gemini_media.API_ROOT}/v1beta/files/abc") in calls


@pytest.mark.asyncio
async def test_quota_error_is_safe_and_uploaded_file_is_deleted(monkeypatch, tmp_path):
    media = tmp_path / "song.mp3"
    media.write_bytes(b"audio-data")
    deleted = False

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal deleted
        if request.url == gemini_media.FILES_UPLOAD_URL:
            return httpx.Response(
                200,
                headers={"x-goog-upload-url": "https://upload.test/session"},
            )
        if str(request.url) == "https://upload.test/session":
            return httpx.Response(
                200,
                json={
                    "file": {
                        "name": "files/song",
                        "uri": "https://files.test/song",
                        "state": "ACTIVE",
                    }
                },
            )
        if request.url == gemini_media.INTERACTIONS_URL:
            return httpx.Response(
                429,
                json={"error": {"message": "secret server details"}},
            )
        if request.method == "DELETE":
            deleted = True
            return httpx.Response(200, json={})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    _client(monkeypatch, handler)

    with pytest.raises(gemini_media.GeminiMediaError) as error:
        await gemini_media.ask_media(
            media=media,
            question="Describe the song.",
            api_key="secret-key",
        )

    assert error.value.status_code == 429
    assert "quota" in str(error.value).lower()
    assert "secret server details" not in str(error.value)
    assert deleted is True


@pytest.mark.asyncio
async def test_rejects_non_media_file(tmp_path):
    document = tmp_path / "notes.txt"
    document.write_text("hello")

    with pytest.raises(gemini_media.GeminiMediaError) as error:
        await gemini_media.ask_media(
            media=Path(document),
            question="Read this.",
            api_key="secret-key",
        )

    assert error.value.status_code == 400
    assert str(error.value) == "Select an audio or video file."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"steps": "not-a-list"},
        {"steps": [{"content": [{"type": "text", "text": "not-json"}]}]},
        {
            "steps": [
                {
                    "content": [
                        {
                            "type": "text",
                            "text": '{"answer":"bad","timestamps":[{"seconds":NaN,"label":"x"}]}',
                        }
                    ]
                }
            ]
        },
    ],
)
async def test_rejects_invalid_response_shapes(monkeypatch, payload):
    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    _client(monkeypatch, handler)

    with pytest.raises(gemini_media.GeminiMediaError) as error:
        await gemini_media.ask_media(
            media="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            question="What happens?",
            api_key="secret-key",
        )

    assert error.value.status_code == 502


@pytest.mark.asyncio
async def test_failed_upload_closes_the_file_before_raising(monkeypatch, tmp_path):
    media = tmp_path / "clip.mp3"
    media.write_bytes(b"audio bytes")
    opened = []
    original_open = Path.open

    def spy_open(self, *args, **kwargs):
        handle = original_open(self, *args, **kwargs)
        if self == media:
            opened.append(handle)
        return handle

    monkeypatch.setattr(Path, "open", spy_open)

    class FailingTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            if request.url.host != "upload.test":
                return httpx.Response(200, headers={"x-goog-upload-url": "https://upload.test/put"})
            async for _chunk in request.stream:
                # Fail after the first chunk, leaving the body generator suspended.
                raise httpx.WriteError("connection dropped")

    async with httpx.AsyncClient(transport=FailingTransport()) as client:
        with pytest.raises(httpx.WriteError):
            await gemini_media._upload_file(client, media, "audio/mpeg", "key")

    assert len(opened) == 1
    assert opened[0].closed
    media.unlink()
