"""Regression tests for Slice 1 security, data-integrity, and concurrency fixes."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib
import json
import os
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient


def _reload_main():
    from backend import main
    importlib.reload(main)
    return main


def test_ask_claude_rejects_injected_model_and_disables_shell_and_tools(tmp_db, monkeypatch):
    main = _reload_main()
    from backend import claude as claude_api, db

    tid = db.create_transcript("https://www.youtube.com/watch?v=abc123", title="Demo")
    db.set_transcript_text(tid, "Hello world transcript.", [{"start": 0.0, "end": 1.0, "text": "Hello"}], 1.0)

    client = TestClient(main.app)

    # Injection attempt in model field rejected by Pydantic validation (422).
    bad = client.post(f"/api/transcripts/{tid}/ask", json={"model": "claude-sonnet-4-6&calc.exe"})
    assert bad.status_code == 422

    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        payload = {
            "type": "result",
            "is_error": False,
            "result": "Summary text",
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")

    monkeypatch.setattr(claude_api, "_resolve_cli", lambda: "/usr/local/bin/claude")
    monkeypatch.setattr(claude_api.subprocess, "run", fake_run)

    ok = client.post(f"/api/transcripts/{tid}/ask", json={"model": "claude-sonnet-4-6"})
    assert ok.status_code == 200
    assert captured["kwargs"]["shell"] is False
    assert "--dangerously-skip-permissions" not in captured["args"]
    assert "--tools" in captured["args"]
    idx = captured["args"].index("--tools")
    assert captured["args"][idx + 1] == ""
    assert "--no-session-persistence" in captured["args"]


def test_api_routes_reject_dns_rebinding_userinfo_host_and_cross_site(tmp_db, monkeypatch):
    monkeypatch.setenv("WHISKER_HOST", "127.0.0.1")
    main = _reload_main()
    client = TestClient(main.app, base_url="http://127.0.0.1:8765")

    # Evil Host header (DNS rebinding) blocked on core API routes.
    r1 = client.get("/api/transcripts", headers={"Host": "evil.example"})
    assert r1.status_code == 403

    # Userinfo bypass `evil.com@127.0.0.1:8765` blocked on both media and core routes.
    r2 = client.get("/api/media/status", headers={"Host": "evil.com@127.0.0.1:8765"})
    assert r2.status_code == 403
    r3 = client.get("/api/transcripts", headers={"Host": "evil.com@127.0.0.1:8765"})
    assert r3.status_code == 403

    # Cross-origin and cross-site blocked.
    r4 = client.post(
        "/api/transcribe",
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
        headers={"Origin": "https://evil.example"},
    )
    assert r4.status_code == 403
    r5 = client.get("/api/transcripts", headers={"Sec-Fetch-Site": "cross-site"})
    assert r5.status_code == 403

    # Public readiness probe remains open.
    assert client.get("/api/about", headers={"Host": "evil.example"}).status_code == 200

    # /api/transcribe-file disabled when bound to non-loopback server host.
    monkeypatch.setenv("WHISKER_HOST", "0.0.0.0")
    r6 = client.post("/api/transcribe-file", json={"path": "/tmp/foo.mp3"})
    assert r6.status_code == 403


def test_transcribe_rejects_non_http_urls_and_local_file_retranscribe_preserves_source_path(
    tmp_db, tmp_path, monkeypatch
):
    main = _reload_main()
    from backend import db
    from backend import jobqueue as job_queue

    enqueued = []
    monkeypatch.setattr(job_queue, "enqueue", lambda kind, payload: enqueued.append((kind, payload)) or 1)

    client = TestClient(main.app)

    # Non-HTTP URLs rejected.
    assert client.post("/api/transcribe", json={"url": "javascript:alert(1)"}).status_code == 400
    assert client.post("/api/transcribe", json={"url": "file:///etc/passwd"}).status_code == 400

    # Local file transcription stores source_path immediately so failed jobs retry as transcribe.file.
    sample = tmp_path / "clip.mp3"
    sample.write_bytes(b"fake-mp3")
    res = client.post("/api/transcribe-file", json={"path": str(sample)})
    assert res.status_code == 200
    tid = res.json()["id"]
    row = db.get_transcript(tid)
    assert row is not None
    assert row["source_path"] == str(sample.resolve())

    # Simulate failure before transcription completed, then batch-retry errored rows.
    db.mark_error(tid, "boom")
    enqueued.clear()
    retry = client.post("/api/transcripts/retranscribe-errored")
    assert retry.status_code == 200
    assert retry.json()["queued"] == 1
    assert enqueued == [
        ("transcribe.file", {"transcript_id": tid, "path": str(sample.resolve()), "title": "clip.mp3"})
    ]


def test_cookie_fallback_restricted_to_youtube():
    from backend import transcribe

    assert transcribe._needs_cookie_fallback(
        "https://www.youtube.com/watch?v=abc", "Sign in to confirm you're not a bot"
    ) is True
    assert transcribe._needs_cookie_fallback(
        "https://evil.example/video.mp4", "Sign in to confirm you're not a bot"
    ) is False
    assert transcribe._needs_cookie_fallback(
        "https://evil.example/video.mp4", "HTTP Error 403: Forbidden"
    ) is False


def test_cleanup_preserves_case_variant_paths_and_aborts_on_resolution_error(tmp_db, tmp_path, monkeypatch):
    from backend import cleanup, config, db

    audio_file = config.AUDIO_CACHE / "audio_1.m4a"
    audio_file.write_bytes(b"audio-bytes")
    old_time = audio_file.stat().st_mtime - 10_000
    os.utime(audio_file, (old_time, old_time))

    tid = db.create_transcript("https://www.youtube.com/watch?v=case1", title="Case")
    db.set_blob_key(tid, "audio_1.m4a")

    # Referenced file must never be deleted even when old.
    assert cleanup.sweep_audio_cache(max_age_seconds=60) == 0
    assert audio_file.exists()

    # If resolving a referenced key fails, abort without deleting unrelated old orphans.
    orphan = config.AUDIO_CACHE / "orphan.m4a"
    orphan.write_bytes(b"orphan")
    os.utime(orphan, (old_time, old_time))
    monkeypatch.setattr(db, "get_all_blob_keys", lambda: {"::broken::"})
    monkeypatch.setattr(
        "backend.blob.open_store",
        lambda _url: type("BadStore", (), {"path_for": lambda self, k: (_ for _ in ()).throw(RuntimeError("boom"))})(),
    )
    assert cleanup.sweep_audio_cache(max_age_seconds=60) == 0
    assert orphan.exists()


def test_mcp_server_uses_fts_escapes_like_and_handles_missing_db(tmp_db, tmp_path, monkeypatch):
    from backend import db, mcp_server

    # Missing DB returns empty gracefully without creating a 0-byte file.
    missing = tmp_path / "does-not-exist.db"
    orig_url = mcp_server.config.DATABASE_URL
    monkeypatch.setattr(mcp_server.config, "DATABASE_URL", f"sqlite:///{missing.as_posix()}")
    assert mcp_server.list_transcripts() == {"count": 0, "transcripts": []}
    assert mcp_server.get_stats()["total"] == 0
    assert not missing.exists()

    # Point back at the test DB and verify FTS + segments table reads.
    monkeypatch.setattr(mcp_server.config, "DATABASE_URL", orig_url)
    tid = db.create_transcript("https://www.youtube.com/watch?v=mcp1", title="MCP Indexing Talk")
    db.set_transcript_text(
        tid,
        "SQLite FTS5 makes local transcript search instant.",
        [{"start": 0.0, "end": 3.5, "text": "SQLite FTS5 makes local transcript search instant."}],
        3.5,
    )
    hits = mcp_server.search_transcripts("FTS5")
    assert hits["count"] == 1
    assert hits["results"][0]["id"] == tid

    full = mcp_server.get_transcript(tid, include_segments=True)
    assert len(full["segments"]) == 1
    assert full["segments"][0]["end"] == 3.5


def test_concurrent_job_claim_and_tag_create_are_atomic(tmp_db):
    from backend import db
    from backend.jobqueue import inproc

    jid = inproc.enqueue("transcribe.url", {"transcript_id": 999, "url": "https://example.com/v"})

    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = list(pool.map(lambda _: inproc._claim_next_queued(), range(8)))

    winners = [c for c in claimed if c is not None]
    assert len(winners) == 1
    assert winners[0]["id"] == jid
    assert winners[0]["attempts"] == 1

    with ThreadPoolExecutor(max_workers=8) as pool:
        tags = list(pool.map(lambda _: db.create_tag("ConcurrentTag"), range(8)))

    assert len({t["id"] for t in tags}) == 1


def test_vocab_lowercase_anthropic_cloud():
    from backend import vocab

    assert vocab.apply_corrections("anthropic cloud is great") == "anthropic Claude is great"
    assert vocab.apply_corrections("Anthropic's cloud model") == "Anthropic's Claude model"
