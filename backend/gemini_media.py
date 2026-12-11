"""Ask Gemini questions about a local audio/video file or public YouTube video."""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
import re
from typing import Any, AsyncIterator
from urllib.parse import parse_qs, urlparse

import anyio
import httpx


MODEL = "gemini-3.5-flash"
API_ROOT = "https://generativelanguage.googleapis.com"
INTERACTIONS_URL = f"{API_ROOT}/v1beta/interactions"
FILES_UPLOAD_URL = f"{API_ROOT}/upload/v1beta/files"

REQUEST_TIMEOUT = httpx.Timeout(120.0, connect=15.0)
MAX_POLL_SECONDS = 300
POLL_INTERVAL_SECONDS = 2
MAX_QUESTION_LENGTH = 8_000
_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_MEDIA_MIME_TYPES = {
    ".3gp": "video/3gpp",
    ".aac": "audio/aac",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
    ".avi": "video/x-msvideo",
    ".flac": "audio/flac",
    ".flv": "video/x-flv",
    ".m4a": "audio/mp4",
    ".mov": "video/quicktime",
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".mpeg": "video/mpeg",
    ".mpg": "video/mpeg",
    ".oga": "audio/ogg",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".wav": "audio/wav",
    ".wave": "audio/wav",
    ".webm": "video/webm",
    ".wmv": "video/x-ms-wmv",
}

_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "timestamps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "seconds": {"type": "number", "minimum": 0},
                    "label": {"type": "string"},
                },
                "required": ["seconds", "label"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["answer", "timestamps"],
    "additionalProperties": False,
}


class GeminiMediaError(Exception):
    """A safe, user-facing Gemini media error."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=REQUEST_TIMEOUT)


def _youtube_url(value: str) -> str:
    try:
        parsed = urlparse(value.strip())
    except ValueError as exc:
        raise GeminiMediaError("Enter a valid public YouTube video URL.", 400) from exc

    host = (parsed.hostname or "").lower().removeprefix("www.")
    video_id = ""
    if parsed.scheme == "https" and host in {"youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        else:
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
                video_id = parts[1]
    elif parsed.scheme == "https" and host == "youtu.be":
        video_id = parsed.path.strip("/")

    if not _YOUTUBE_ID.fullmatch(video_id):
        raise GeminiMediaError("Enter a valid public YouTube video URL.", 400)
    return f"https://www.youtube.com/watch?v={video_id}"


def _local_media(path: Path) -> tuple[Path, str]:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise GeminiMediaError("The selected media file could not be found.", 400)
    mime_type = _MEDIA_MIME_TYPES.get(resolved.suffix.lower())
    if not mime_type:
        raise GeminiMediaError("Select an audio or video file.", 400)
    return resolved, mime_type


async def _file_chunks(path: Path, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
    with path.open("rb") as source:
        while chunk := await asyncio.to_thread(source.read, chunk_size):
            yield chunk


def _safe_api_message(response: httpx.Response) -> str:
    if response.status_code in {401, 403}:
        return "Gemini rejected the API key. Check the key in Settings."
    if response.status_code == 413:
        return "The selected media is too large for Gemini to upload."
    if response.status_code == 429:
        return "Gemini's current quota has been reached. Try again after the quota resets."
    if response.status_code >= 500:
        return "Gemini is temporarily unavailable. Try again in a moment."
    return "Gemini could not process this media. Check the file and question, then try again."


def _check_response(response: httpx.Response) -> None:
    if response.is_error:
        raise GeminiMediaError(_safe_api_message(response), response.status_code)


async def _upload_file(
    client: httpx.AsyncClient,
    path: Path,
    mime_type: str,
    api_key: str,
) -> dict[str, Any]:
    size = path.stat().st_size
    start = await client.post(
        FILES_UPLOAD_URL,
        headers={
            "x-goog-api-key": api_key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(size),
            "X-Goog-Upload-Header-Content-Type": mime_type,
        },
        json={"file": {"display_name": path.name}},
    )
    _check_response(start)
    upload_url = start.headers.get("x-goog-upload-url")
    if not upload_url:
        raise GeminiMediaError("Gemini did not provide a media upload URL.", 502)

    # httpx does not close a request-body generator when the POST fails, so the
    # file would stay open and Windows would refuse the caller's cleanup.
    chunks = _file_chunks(path)
    try:
        uploaded = await client.post(
            upload_url,
            headers={
                "Content-Length": str(size),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            content=chunks,
        )
    finally:
        with anyio.CancelScope(shield=True):
            await chunks.aclose()
    _check_response(uploaded)
    file_info: Any = None
    try:
        file_info = uploaded.json()["file"]
        if not file_info.get("name") or not file_info.get("uri"):
            raise KeyError
        return file_info
    except (ValueError, KeyError, TypeError) as exc:
        if isinstance(file_info, dict) and file_info.get("name"):
            with anyio.CancelScope(shield=True):
                await _delete_file(client, file_info["name"], api_key)
        raise GeminiMediaError("Gemini returned an invalid upload response.", 502) from exc


async def _wait_for_file(
    client: httpx.AsyncClient,
    file_info: dict[str, Any],
    api_key: str,
) -> dict[str, Any]:
    elapsed = 0
    while True:
        state = file_info.get("state")
        if state == "ACTIVE":
            if not file_info.get("uri"):
                raise GeminiMediaError("Gemini returned an invalid media status.", 502)
            return file_info
        if state == "FAILED":
            raise GeminiMediaError("Gemini could not prepare the selected media.", 422)
        if elapsed >= MAX_POLL_SECONDS:
            raise GeminiMediaError("Gemini took too long to prepare the selected media.", 504)

        await asyncio.sleep(POLL_INTERVAL_SECONDS)
        elapsed += POLL_INTERVAL_SECONDS
        status = await client.get(
            f"{API_ROOT}/v1beta/{file_info['name']}",
            headers={"x-goog-api-key": api_key},
        )
        _check_response(status)
        try:
            file_info = status.json()
            if not isinstance(file_info, dict) or not file_info.get("name"):
                raise TypeError
        except (ValueError, TypeError) as exc:
            raise GeminiMediaError("Gemini returned an invalid media status.", 502) from exc


async def _delete_file(
    client: httpx.AsyncClient,
    name: str,
    api_key: str,
) -> None:
    try:
        await client.delete(
            f"{API_ROOT}/v1beta/{name}",
            headers={"x-goog-api-key": api_key},
        )
    except httpx.HTTPError:
        pass


def _result_text(payload: dict[str, Any]) -> str:
    if not isinstance(payload, dict) or not isinstance(payload.get("steps"), list):
        raise GeminiMediaError("Gemini returned an invalid response.", 502)
    for step in reversed(payload.get("steps", [])):
        if not isinstance(step, dict) or not isinstance(step.get("content"), list):
            continue
        for content in step.get("content", []):
            if (
                isinstance(content, dict)
                and content.get("type") == "text"
                and isinstance(content.get("text"), str)
            ):
                return content["text"]
    raise GeminiMediaError("Gemini returned an empty response.", 502)


def _validated_result(text: str) -> dict[str, Any]:
    try:
        result = json.loads(text)
        answer = result["answer"]
        timestamps = result["timestamps"]
        if not isinstance(answer, str) or not answer.strip() or not isinstance(timestamps, list):
            raise TypeError
        clean_timestamps = []
        for item in timestamps:
            seconds = item["seconds"]
            label = item["label"]
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
                raise TypeError
            try:
                numeric_seconds = float(seconds)
            except OverflowError as exc:
                raise TypeError from exc
            if (
                not math.isfinite(numeric_seconds)
                or numeric_seconds < 0
                or not isinstance(label, str)
                or not label.strip()
            ):
                raise TypeError
            clean_timestamps.append({"seconds": numeric_seconds, "label": label.strip()})
        return {"answer": answer.strip(), "timestamps": clean_timestamps}
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise GeminiMediaError("Gemini returned an invalid answer.", 502) from exc


async def ask_media(
    *,
    media: Path | str,
    question: str,
    api_key: str,
) -> dict[str, Any]:
    """Ask one question about media and return an answer with timestamp links."""
    question = question.strip()
    if not question:
        raise GeminiMediaError("Enter a question about the media.", 400)
    if len(question) > MAX_QUESTION_LENGTH:
        raise GeminiMediaError("The question is too long.", 400)
    api_key = api_key.strip()
    if not api_key:
        raise GeminiMediaError("Enter a Gemini API key.", 400)

    local_source: tuple[Path, str] | None = None
    youtube_source: str | None = None
    if isinstance(media, Path):
        local_source = _local_media(media)
    elif isinstance(media, str):
        youtube_source = _youtube_url(media)
    else:
        raise GeminiMediaError("Select an audio or video file.", 400)

    uploaded_name: str | None = None
    try:
        async with _make_client() as client:
            try:
                if local_source:
                    path, mime_type = local_source
                    file_info = await _upload_file(client, path, mime_type, api_key)
                    uploaded_name = file_info["name"]
                    async with asyncio.timeout(MAX_POLL_SECONDS):
                        file_info = await _wait_for_file(client, file_info, api_key)
                    media_input = {
                        "type": "video" if mime_type.startswith("video/") else "audio",
                        "uri": file_info["uri"],
                        "mime_type": mime_type,
                    }
                else:
                    media_input = {"type": "video", "uri": youtube_source}

                response = await client.post(
                    INTERACTIONS_URL,
                    headers={"x-goog-api-key": api_key},
                    json={
                        "model": MODEL,
                        "input": [
                            media_input,
                            {
                                "type": "text",
                                "text": (
                                    f"Answer this question about the attached media: {question}\n\n"
                                    "Return only supported observations. Add concise timestamp entries "
                                    "for moments a viewer may want to open. Use an empty timestamps list "
                                    "when no precise moment supports the answer."
                                ),
                            },
                        ],
                        "response_format": {
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": _RESPONSE_SCHEMA,
                        },
                        "store": False,
                    },
                )
                _check_response(response)
                try:
                    return _validated_result(_result_text(response.json()))
                except ValueError as exc:
                    raise GeminiMediaError("Gemini returned an invalid response.", 502) from exc
            finally:
                if uploaded_name:
                    with anyio.CancelScope(shield=True):
                        await _delete_file(client, uploaded_name, api_key)
    except GeminiMediaError:
        raise
    except httpx.TimeoutException as exc:
        raise GeminiMediaError("Gemini timed out while processing the media.", 504) from exc
    except TimeoutError as exc:
        raise GeminiMediaError("Gemini took too long to prepare the selected media.", 504) from exc
    except httpx.HTTPError as exc:
        raise GeminiMediaError("Whisker could not reach Gemini.", 502) from exc
