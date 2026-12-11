"""End-to-end smoke: POST /api/transcribe, worker runs (mocked), row completes."""
import asyncio
from fastapi.testclient import TestClient


def test_full_pipeline_with_mocked_whisper(tmp_db, monkeypatch, tmp_path):
    """Replace transcribe.run_pipeline with a stub and drive the full flow."""
    import importlib
    import backend.main as main_module
    importlib.reload(main_module)
    from backend import jobqueue as job_queue

    def fake_run_pipeline(url, progress_cb=None, transcript_id=None):
        if progress_cb:
            progress_cb("downloading")
        if progress_cb:
            progress_cb("transcribing")
        return {
            "title": "Fake Title",
            "text": "hello world",
            "segments": [{"start": 0.0, "end": 1.0, "text": "hello world"}],
            "duration": 1.0,
            "audio_path": None,
        }

    import backend.transcribe
    monkeypatch.setattr(backend.transcribe, "run_pipeline", fake_run_pipeline)

    # Re-register the handler so the wrapper closes over the patched function.
    def handler(payload):
        tid = payload["transcript_id"]
        url = payload["url"]
        result = backend.transcribe.run_pipeline(url, transcript_id=tid)
        tmp_db.set_title(tid, result["title"])
        tmp_db.set_transcript_text(
            tid,
            text=result["text"],
            segments=result["segments"],
            duration=result["duration"],
        )
        return {"transcript_id": tid}

    job_queue.register_handler("transcribe.url", handler)

    client = TestClient(main_module.app)
    r = client.post("/api/transcribe", json={"url": "https://example.com/vid"})
    assert r.status_code == 200
    tid = r.json()["id"]

    # Drive the worker manually (TestClient doesn't await startup tasks cleanly).
    asyncio.run(job_queue.run_worker_once())

    row = tmp_db.get_transcript(tid)
    assert row["status"] == "done"
    assert row["title"] == "Fake Title"
    assert row["text"] == "hello world"
    assert row["segments"] == [{"start": 0.0, "end": 1.0, "text": "hello world"}]
    assert row["duration"] == 1.0
