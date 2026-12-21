"""Regression tests for Slice 4 fixes (list_transcripts, settings, visual_export,
gemini_media, studio_media, model-preload lock, and config)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib
import io
import threading
import time
from pathlib import Path

import anyio
import av
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event


def test_list_transcripts_batches_tags_in_two_queries_without_segments_or_text(tmp_db):
    from backend import database

    tag = tmp_db.create_tag("python")
    ids = []
    for i in range(6):
        tid = tmp_db.create_transcript(url=f"https://example.com/{i}", title=f"Talk {i}")
        tmp_db.set_transcript_text(
            tid,
            text=f"Body text {i}",
            segments=[{"start": 0.0, "end": 1.0, "text": f"Body text {i}"}],
            duration=1.0,
        )
        tmp_db.add_tag_to_transcript(tid, tag["id"])
        ids.append(tid)

    statements: list[str] = []

    def _before_cursor_execute(_conn, _cursor, statement, _params, _ctx, _many):
        statements.append(statement)

    event.listen(database.engine, "before_cursor_execute", _before_cursor_execute)
    try:
        rows = tmp_db.list_transcripts()
    finally:
        event.remove(database.engine, "before_cursor_execute", _before_cursor_execute)

    assert len(statements) == 2
    assert [r["id"] for r in rows] == list(reversed(ids))
    assert all(r["tags"] == [{"id": tag["id"], "name": "python"}] for r in rows)
    assert all(r["segments"] is None for r in rows)
    assert all(r["text"] is None for r in rows)
    assert all(r["audio_path"] is None for r in rows)


def test_settings_load_honors_explicit_env_and_defaults(tmp_db, monkeypatch):
    from backend import settings

    for key in ("WHISPER_MODEL", "WHISPER_DEVICE", "WHISPER_COMPUTE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(settings, "has_mlx", lambda: False)
    default_s = settings.Settings.load()
    assert (default_s.model, default_s.device, default_s.compute) == (
        "large-v3-turbo",
        "auto",
        "int8_float16",
    )

    monkeypatch.setenv("WHISPER_MODEL", "large-v3")
    monkeypatch.setenv("WHISPER_DEVICE", "cuda")
    monkeypatch.setenv("WHISPER_COMPUTE", "float16")
    explicit_s = settings.Settings.load()
    assert (explicit_s.model, explicit_s.device, explicit_s.compute) == (
        "large-v3",
        "cuda",
        "float16",
    )


def test_config_honors_whisper_model_dir(tmp_db, tmp_path, monkeypatch):
    from backend import config

    custom_models = tmp_path / "custom-models"
    monkeypatch.setenv("WHISPER_MODEL_DIR", str(custom_models))
    importlib.reload(config)
    try:
        assert config.MODEL_CACHE == custom_models
        assert custom_models.is_dir()
    finally:
        monkeypatch.delenv("WHISPER_MODEL_DIR", raising=False)
        importlib.reload(config)


def test_model_preload_lock_spawns_only_one_worker_under_concurrency(tmp_db, monkeypatch):
    from backend import main, transcribe

    importlib.reload(main)
    transcribe.invalidate_model()

    calls = 0
    calls_lock = threading.Lock()
    release = threading.Event()

    def fake_warm():
        nonlocal calls
        with calls_lock:
            calls += 1
        release.wait(timeout=2)

    monkeypatch.setattr(transcribe, "warm_model_in_worker", fake_warm)
    client = TestClient(main.app)

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: client.post("/api/model-preload").json(), range(8)))
        started = [r for r in responses if "already" not in r]
        already = [r for r in responses if r.get("already") == "loading"]
        assert len(started) == 1
        assert len(already) == 7
        # Let the single spawned thread reach fake_warm.
        deadline = time.monotonic() + 2.0
        while calls == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert calls == 1
    finally:
        release.set()
        transcribe.invalidate_model()


def test_visual_export_handles_odd_dimensions_final_bucket_and_deleting_guard(tmp_path, monkeypatch):
    from backend import config, visual_export

    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")

    # Odd dimensions (1279x719) round down to even (1278x718) and encode cleanly.
    rgb = np.zeros((719, 1279, 3), dtype=np.uint8)
    frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
    out_jpg = tmp_path / "odd.jpg"
    visual_export._write_jpeg(frame, out_jpg)
    assert out_jpg.exists() and out_jpg.stat().st_size > 0
    with av.open(str(out_jpg)) as container:
        decoded = next(container.decode(video=0))
        assert (decoded.width, decoded.height) == (1278, 718)

    # Final bucket includes timestamp == duration.
    segments = [{"start": 0.0, "end": 60.0, "text": "End frame"}]
    selected = visual_export.select_candidates(
        [{"timestamp": 60.0, "reason": "screen change", "score": 90.0}],
        segments,
        duration=60.0,
        max_images=6,
    )
    assert len(selected) == 1
    assert selected[0]["timestamp"] == pytest.approx(59.95)

    # mark_pending / mark_error / dispatch bail out while tid is in _deleting.
    visual_export._deleting.add(4242)
    try:
        assert visual_export.mark_pending(4242)["status"] == "none"
        assert visual_export.mark_error(4242, "err")["status"] == "none"
        assert visual_export.dispatch(4242)["status"] == "none"
        assert not visual_export.manifest_path(4242).exists()
    finally:
        visual_export._deleting.discard(4242)


@pytest.mark.asyncio
async def test_gemini_media_shields_remote_delete_on_cancel(monkeypatch, tmp_path):
    from backend import gemini_media

    media = tmp_path / "clip.mp4"
    media.write_bytes(b"video-data")
    deleted = False
    in_interactions = anyio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal deleted
        if request.url == gemini_media.FILES_UPLOAD_URL:
            return httpx.Response(200, headers={"x-goog-upload-url": "https://upload.test/s"})
        if str(request.url) == "https://upload.test/s":
            return httpx.Response(
                200,
                json={"file": {"name": "files/cancel-me", "uri": "https://files.test/c", "state": "ACTIVE"}},
            )
        if request.url == gemini_media.INTERACTIONS_URL:
            in_interactions.set()
            await anyio.sleep_forever()
        if request.method == "DELETE":
            deleted = True
            return httpx.Response(200, json={})
        raise AssertionError(f"Unexpected: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(gemini_media, "_make_client", lambda: httpx.AsyncClient(transport=transport))

    async def run_ask():
        await gemini_media.ask_media(media=media, question="What happens?", api_key="secret")

    async with anyio.create_task_group() as group:
        group.start_soon(run_ask)
        await in_interactions.wait()
        group.cancel_scope.cancel()

    assert deleted is True


@pytest.mark.parametrize("status_code", [422, 504])
def test_ask_media_forwards_422_and_504_and_handles_whitespace_turn_content(tmp_db, monkeypatch, status_code):
    from backend import main, studio

    importlib.reload(main)
    monkeypatch.setattr(main.credentials, "load_gemini_api_key", lambda: "saved-key")

    async def failing_ask(**kwargs):
        raise main.gemini_media.GeminiMediaError("upstream issue", status_code)

    monkeypatch.setattr(main.gemini_media, "ask_media", failing_ask)
    client = TestClient(main.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50_000))
    resp = client.post(
        "/api/media/ask",
        data={"url": "https://youtu.be/dQw4w9WgXcQ", "question": "Check status"},
    )
    assert resp.status_code == status_code

    # Whitespace-only turn_content falls back to clean_question when saving to session.
    session = studio.create_session(
        title="YT", source_type="youtube", source_url="https://youtu.be/dQw4w9WgXcQ",
        source_label="YT", mode="ask",
    )

    async def ok_ask(**kwargs):
        return {"answer": "All good", "timestamps": []}

    monkeypatch.setattr(main.gemini_media, "ask_media", ok_ask)
    ok = client.post(
        "/api/media/ask",
        data={
            "session_id": str(session["id"]),
            "question": "Real question",
            "turn_content": "   ",
        },
    )
    assert ok.status_code == 200
    saved = studio.get_session(session["id"])
    assert saved["turns"][0]["content"] == "Real question"


def test_studio_media_falls_back_to_copy_when_hardlink_fails(tmp_db, monkeypatch):
    from backend import config, jobqueue, studio, studio_media
    from backend.main import app

    monkeypatch.setattr(jobqueue, "enqueue", lambda *args: None)
    sid = studio.create_session(
        title="ExFAT test", source_type="file", source_label="take.wav", mode="ask"
    )["id"]
    studio_media._save(sid, "take.wav", io.BytesIO(b"exfat-bytes"))

    def deny_link(_src, _dst):
        raise OSError("hard links unsupported on exFAT")

    monkeypatch.setattr(studio_media.os, "link", deny_link)

    directory, lease = studio_media._open_lease(sid)
    try:
        assert lease.read_bytes() == b"exfat-bytes"
    finally:
        studio_media._close_lease(directory)

    client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 49000))
    res = client.post(f"/api/studio/sessions/{sid}/transcribe")
    assert res.is_success, res.text
    assert (config.APP_DATA / "studio-transcripts" / f"{sid}.wav").read_bytes() == b"exfat-bytes"
