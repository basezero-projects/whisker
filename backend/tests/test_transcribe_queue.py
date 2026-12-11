"""POST /api/transcribe enqueues a job via the queue; worker runs the handler."""


def test_post_transcribe_enqueues_job(tmp_db, monkeypatch):
    """Verify that a transcribe request writes a row to the jobs table."""
    from fastapi.testclient import TestClient

    # Stub the handler so it doesn't actually call yt-dlp/faster-whisper.
    captured = []

    def fake_handler(payload):
        captured.append(payload)
        return {"ok": True}

    import importlib
    import backend.main as main_module
    importlib.reload(main_module)

    # Re-register the handler pointing at our fake so we don't require GPU during tests.
    from backend.jobqueue import register_handler
    register_handler("transcribe.url", fake_handler)

    client = TestClient(main_module.app)
    r = client.post("/api/transcribe", json={"url": "https://example.com/vid"})
    assert r.status_code == 200
    body = r.json()
    assert "id" in body
    assert body["status"] == "pending"

    # Job row should exist.
    from backend import database
    from sqlalchemy import text
    with database.SessionLocal() as s:
        count = s.execute(text("SELECT COUNT(*) FROM jobs WHERE type='transcribe.url'")).scalar()
    assert count == 1
