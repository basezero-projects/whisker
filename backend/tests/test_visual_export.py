from pathlib import Path
import threading
import time

import pytest


def _done_transcript(db, source: Path, *, title: str = "Settings [guide]") -> int:
    tid = db.create_transcript("file://" + source.as_posix(), title=title)
    db.set_source_path(tid, str(source))
    db.set_transcript_text(
        tid,
        text="Open settings. Change the value.",
        segments=[
            {"start": 0.0, "end": 10.0, "text": "Open settings."},
            {"start": 10.0, "end": 20.0, "text": "Change the value."},
        ],
        duration=20.0,
    )
    return tid


def test_candidate_selection_keeps_timeline_coverage_and_alignment():
    from backend import visual_export

    segments = [
        {"start": 0.0, "end": 100.0, "text": "Introduction"},
        {"start": 100.0, "end": 200.0, "text": "Look here and click this button"},
        {"start": 200.0, "end": 300.0, "text": "Result"},
    ]
    candidates = visual_export.transcript_candidates(segments, 300.0)
    candidates.extend([
        {"timestamp": 15.0, "reason": "screen change", "score": 60.0},
        {"timestamp": 285.0, "reason": "screen change", "score": 60.0},
    ])
    selected = visual_export.select_candidates(candidates, segments, 300.0, max_images=6)

    assert selected[0]["timestamp"] < 50
    assert selected[-1]["timestamp"] > 250
    cue = next(item for item in selected if item["reason"] == "spoken cue")
    assert cue["segment_index"] == 1
    assert cue["segment_start"] == 100.0


def test_export_preserves_edited_text_and_uses_relative_safe_image_links(tmp_db, tmp_path, monkeypatch):
    from backend import config, visual_export

    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video fixture")
    tid = _done_transcript(tmp_db, source)
    tmp_db.set_text_only(tid, "My edited transcript with [extra] detail.")
    image_dir = visual_export.visual_dir(tid) / "images"
    image_dir.mkdir(parents=True)
    image = image_dir / "frame-001-0-05.jpg"
    image.write_bytes(b"jpeg fixture")
    visual_export._write_manifest(tid, visual_export._status("done", images=[{
        "timestamp": 5.0,
        "segment_start": 0.0,
        "segment_index": 0,
        "file": "images/frame-001-0-05.jpg",
        "url": f"/api/transcripts/{tid}/visual/images/frame-001-0-05.jpg",
        "reason": "timeline coverage",
    }]))

    result = visual_export.export_markdown(tid, output_root=tmp_path / "exports")
    markdown = Path(result["markdown_path"]).read_text(encoding="utf-8")

    assert "## Current edited transcript" in markdown
    assert "My edited transcript with [extra] detail." in markdown
    assert "## Original timed transcript and screenshots" in markdown
    assert "Open settings." in markdown
    assert "(images/frame-001-0-05.jpg)" in markdown
    assert "open and inspect the linked images" in markdown.lower()
    assert Path(result["export_dir"], "images", image.name).read_bytes() == b"jpeg fixture"


def test_image_lookup_rejects_unlisted_and_traversal_paths(tmp_path, monkeypatch):
    from backend import config, visual_export

    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    root = visual_export.visual_dir(7)
    (root / "images").mkdir(parents=True)
    (root / "images" / "allowed.jpg").write_bytes(b"ok")
    visual_export._write_manifest(7, visual_export._status("done", images=[{
        "file": "images/allowed.jpg", "timestamp": 1.0, "segment_start": 0.0,
        "segment_index": 0, "url": "/image", "reason": "screen change",
    }]))

    assert visual_export.image_path(7, "allowed.jpg") is not None
    assert visual_export.image_path(7, "not-listed.jpg") is None
    assert visual_export.image_path(7, "../manifest.json") is None


def test_adjacent_image_dedup_ignores_noise_but_preserves_local_changes():
    import numpy as np

    from backend import visual_export

    original = np.full((90, 160), 100, dtype=np.int16)
    noisy_repeat = original.copy()
    noisy_repeat[::2, ::2] += 1
    changed_setting = noisy_repeat.copy()
    changed_setting[30:40, 60:80] += 30

    assert visual_export._frames_near_duplicate(noisy_repeat, original) is True
    assert visual_export._frames_near_duplicate(changed_setting, noisy_repeat) is False
    assert visual_export._frames_near_duplicate(original, changed_setting) is False


def test_audio_only_source_records_retryable_visual_error(tmp_db, tmp_path, monkeypatch):
    from backend import config, visual_export

    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    source = tmp_path / "recording.wav"
    source.write_bytes(b"audio fixture")
    tid = _done_transcript(tmp_db, source, title="Audio")

    with pytest.raises(visual_export.VisualExportError, match="audio only"):
        visual_export.generate(tid)

    state = visual_export.read_manifest(tid)
    assert state["status"] == "error"
    assert "audio only" in state["error"]
    assert tmp_db.get_transcript(tid)["status"] == "done"


def test_visual_dispatch_is_idempotent_and_cleanup_cancels_pending(tmp_db, tmp_path, monkeypatch):
    from backend import config, visual_export

    class FakeFuture:
        def __init__(self):
            self.cancelled = False

        def done(self):
            return False

        def cancel(self):
            self.cancelled = True
            if hasattr(self, "callback"):
                self.callback(self)
            return True

        def add_done_callback(self, callback):
            self.callback = callback

    class FakeExecutor:
        def __init__(self):
            self.calls = []

        def submit(self, fn, *args, **kwargs):
            future = FakeFuture()
            self.calls.append((fn, args, kwargs, future))
            return future

    fake = FakeExecutor()
    original_video = tmp_path / "original.mp4"
    original_video.write_bytes(b"user file")
    tid = _done_transcript(tmp_db, original_video)
    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    monkeypatch.setattr(visual_export, "_executor", fake)
    visual_export._futures.clear()
    try:
        first = visual_export.dispatch(tid)
        second = visual_export.dispatch(tid)
        assert first["status"] == "pending"
        assert second["status"] == "pending"
        assert len(fake.calls) == 1

        future = fake.calls[0][3]
        visual_export.delete_visuals(tid)
        assert future.cancelled is True
        assert len(fake.calls) == 1
        assert visual_export.read_manifest(tid)["status"] == "none"
        assert original_video.read_bytes() == b"user file"
    finally:
        visual_export._futures.clear()


def test_delete_cancels_running_generation_without_waiting_or_republishing(tmp_db, tmp_path, monkeypatch):
    from backend import config, visual_export

    source = tmp_path / "running.mp4"
    source.write_bytes(b"video fixture")
    tid = _done_transcript(tmp_db, source)
    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    state = visual_export.mark_pending(tid)
    cancel_event = threading.Event()
    started = threading.Event()

    def blocked_scene(_source, worker_cancel):
        started.set()
        assert worker_cancel.wait(timeout=2)
        raise visual_export._CancelledVisual()

    class RunningFuture:
        def done(self):
            return False

        def cancel(self):
            return False

    monkeypatch.setattr(visual_export, "scene_candidates", blocked_scene)
    worker = threading.Thread(target=visual_export.generate, args=(tid,), kwargs={
        "require_pending": True,
        "generation": state["generation"],
        "cancel_event": cancel_event,
    })
    visual_export._futures[tid] = RunningFuture()
    visual_export._cancel_events[tid] = cancel_event
    worker.start()
    assert started.wait(timeout=2)

    began = time.monotonic()
    visual_export.delete_visuals(tid)
    elapsed = time.monotonic() - began
    worker.join(timeout=2)

    assert elapsed < 0.5
    assert not worker.is_alive()
    assert visual_export.read_manifest(tid)["status"] == "none"
    assert not visual_export.visual_dir(tid).exists()


def test_playlist_visual_mode_marks_and_propagates_each_job(tmp_db, tmp_path, monkeypatch):
    import importlib
    import json

    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from backend import config, database
    from backend.models import Job

    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    import backend.main as main_module
    importlib.reload(main_module)

    response = TestClient(main_module.app).post("/api/playlist/submit", json={
        "urls": ["https://example.com/one", "https://example.com/two"],
        "visual_mode": True,
    })

    assert response.status_code == 200
    assert response.json()["queued"] == 2
    with database.SessionLocal() as session:
        jobs = session.execute(select(Job).where(Job.type == "transcribe.url")).scalars().all()
    assert len(jobs) == 2
    assert all(json.loads(job.payload)["visual_mode"] is True for job in jobs)
    assert all(main_module.visual_export.read_manifest(i)["status"] == "pending" for i in (1, 2))


def test_url_and_file_visual_mode_propagate_to_transcription_jobs(tmp_db, tmp_path, monkeypatch):
    import importlib
    import json

    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from backend import config, database
    from backend.models import Job

    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    import backend.main as main_module
    importlib.reload(main_module)
    client = TestClient(main_module.app)
    local_video = tmp_path / "tutorial.mp4"
    local_video.write_bytes(b"fixture")

    url_response = client.post("/api/transcribe", json={
        "url": "https://example.com/tutorial", "visual_mode": True,
    })
    file_response = client.post("/api/transcribe-file", json={
        "path": str(local_video), "visual_mode": True,
    })

    assert url_response.status_code == 200
    assert file_response.status_code == 200
    with database.SessionLocal() as session:
        jobs = session.execute(select(Job).order_by(Job.id)).scalars().all()
    payloads = [json.loads(job.payload) for job in jobs]
    assert [job.type for job in jobs] == ["transcribe.url", "transcribe.file"]
    assert all(payload["visual_mode"] is True for payload in payloads)
    assert main_module.visual_export.read_manifest(url_response.json()["id"])["status"] == "pending"
    assert main_module.visual_export.read_manifest(file_response.json()["id"])["status"] == "pending"


def test_generate_endpoint_is_idempotent_for_active_request(tmp_db, tmp_path, monkeypatch):
    import importlib

    from fastapi.testclient import TestClient

    from backend import config, visual_export

    class PendingFuture:
        def done(self):
            return False

        def cancel(self):
            return True

        def add_done_callback(self, callback):
            self.callback = callback

    class FakeExecutor:
        def __init__(self):
            self.count = 0

        def submit(self, fn, *args, **kwargs):
            self.count += 1
            return PendingFuture()

    monkeypatch.setattr(config, "VISUAL_CACHE", tmp_path / "visuals")
    source = tmp_path / "ready.mp4"
    source.write_bytes(b"fixture")
    tid = _done_transcript(tmp_db, source)
    fake = FakeExecutor()
    monkeypatch.setattr(visual_export, "_executor", fake)
    visual_export._futures.clear()
    import backend.main as main_module
    importlib.reload(main_module)
    client = TestClient(main_module.app)
    try:
        first = client.post(f"/api/transcripts/{tid}/visual")
        second = client.post(f"/api/transcripts/{tid}/visual")
        assert first.status_code == 202
        assert second.status_code == 202
        assert first.json()["status"] == "pending"
        assert second.json()["status"] == "pending"
        assert fake.count == 1
    finally:
        visual_export._futures.clear()
