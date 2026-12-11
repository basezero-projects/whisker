import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_db, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from backend import main

    return TestClient(
        main.app,
        base_url="http://127.0.0.1:8765",
        client=("127.0.0.1", 50_000),
    )


def _create_session(client):
    response = client.post(
        "/api/studio/sessions",
        json={
            "title": "Arrangement notes",
            "source_type": "youtube",
            "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "source_label": "Demo song",
            "mode": "music",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_studio_session_turn_and_note_crud_is_durable(client):
    created = _create_session(client)
    session_id = created["id"]

    changed = client.patch(
        f"/api/studio/sessions/{session_id}",
        json={"title": "New arrangement notes", "mode": "tutorial"},
    )
    assert changed.status_code == 200
    assert changed.json()["title"] == "New arrangement notes"

    turn = client.post(
        f"/api/studio/sessions/{session_id}/turns",
        json={
            "role": "assistant",
            "content": "The bridge starts around 1:20.",
            "timestamps": [{"seconds": 80, "label": "Bridge"}],
            "playback_seconds": 74.5,
        },
    )
    assert turn.status_code == 201

    note = client.post(
        f"/api/studio/sessions/{session_id}/notes",
        json={"seconds": 80, "label": "Bridge", "body": "Try a wider guitar part."},
    )
    assert note.status_code == 201
    note_id = note.json()["id"]

    updated = client.patch(
        f"/api/studio/sessions/{session_id}/notes/{note_id}",
        json={"body": "Try a wider guitar part here."},
    )
    assert updated.status_code == 200
    assert updated.json()["body"].endswith("here.")

    reopened = client.get(f"/api/studio/sessions/{session_id}")
    assert reopened.status_code == 200
    body = reopened.json()
    assert body["session"]["mode"] == "tutorial"
    assert body["turns"][0]["mode"] == "tutorial"
    assert body["turns"][0]["timestamps"] == [{"seconds": 80.0, "label": "Bridge"}]
    assert body["notes"][0]["body"].endswith("here.")

    listed = client.get("/api/studio/sessions")
    assert [row["id"] for row in listed.json()] == [session_id]

    assert client.delete(f"/api/studio/sessions/{session_id}/notes/{note_id}").status_code == 204
    assert client.delete(f"/api/studio/sessions/{session_id}").status_code == 204
    assert client.get(f"/api/studio/sessions/{session_id}").status_code == 404


def test_studio_routes_are_local_only(tmp_db):
    from backend import main

    remote = TestClient(
        main.app,
        base_url="http://127.0.0.1:8765",
        client=("203.0.113.12", 50_000),
    )
    assert remote.get("/api/studio/sessions").status_code == 403


def test_media_ask_uses_session_context_and_persists_exchange(client, monkeypatch):
    from backend import main

    session_id = _create_session(client)["id"]
    for role, content in [("user", "Where is the intro?"), ("assistant", "It ends at 15 seconds.")]:
        assert client.post(
            f"/api/studio/sessions/{session_id}/turns", json={"role": role, "content": content}
        ).status_code == 201
    captured = {}

    async def fake_ask_media(*, media, question, api_key):
        captured.update(media=media, question=question, api_key=api_key)
        return {
            "answer": "The chorus enters at 42 seconds.",
            "timestamps": [{"seconds": 42, "label": "Chorus"}],
        }

    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)
    response = client.post(
        "/api/media/ask",
        data={
            "session_id": session_id,
            "question": "Where is the chorus?",
            "turn_content": "And where is the chorus?",
            "api_key": "request-key",
            "mode": "music",
            "playback_seconds": "30.5",
        },
    )

    assert response.status_code == 200
    assert captured["media"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert "Current playback position: 30.500 seconds" in captured["question"]
    assert "assistant: It ends at 15 seconds." in captured["question"]

    reopened = client.get(f"/api/studio/sessions/{session_id}").json()
    assert [turn["role"] for turn in reopened["turns"]] == ["user", "assistant", "user", "assistant"]
    assert reopened["turns"][2]["content"] == "And where is the chorus?"
    assert reopened["turns"][3]["timestamps"][0]["seconds"] == 42


def _ask_capturing(client, monkeypatch, **data):
    from backend import main

    captured = {}

    async def fake_ask_media(*, media, question, api_key):
        captured["question"] = question
        return {"answer": "ok", "timestamps": []}

    monkeypatch.setattr(main.gemini_media, "ask_media", fake_ask_media)
    response = client.post("/api/media/ask", data={"question": "Next?", "api_key": "k", **data})
    assert response.status_code == 200, response.text
    return captured["question"]


def _add_turn(client, session_id, role, content):
    assert client.post(
        f"/api/studio/sessions/{session_id}/turns", json={"role": role, "content": content}
    ).status_code == 201


def test_long_saved_answer_never_blocks_later_questions(client, monkeypatch):
    session_id = _create_session(client)["id"]
    _add_turn(client, session_id, "user", "q")
    _add_turn(client, session_id, "assistant", "a" * 40_000)
    question = _ask_capturing(client, monkeypatch, session_id=session_id)
    assert "assistant: " + "a" * 1_000 in question
    assert "a" * 1_001 not in question


def test_history_keeps_last_eight_turns_within_total_cap(client, monkeypatch):
    session_id = _create_session(client)["id"]
    for index in range(12):
        _add_turn(client, session_id, "user" if index % 2 == 0 else "assistant", f"turn{index:02d} " + "x" * 900)
    question = _ask_capturing(client, monkeypatch, session_id=session_id)
    history = question.split("Recent conversation:\n", 1)[1].split("\n\nCurrent question:")[0]
    assert len(history) <= 3_500
    assert "turn11" in history
    assert "turn04" not in history
    assert history.count("turn") <= 8
    kept = [int(part[:2]) for part in history.split("turn")[1:]]
    assert kept == sorted(kept) and kept[-1] == 11


def test_history_keeps_only_the_last_eight_short_turns(client, monkeypatch):
    session_id = _create_session(client)["id"]
    roles = ["user", "assistant"]
    for index in range(12):
        _add_turn(client, session_id, roles[index % 2], f"turn{index:02d}")
    question = _ask_capturing(client, monkeypatch, session_id=session_id)
    history = question.split("Recent conversation:\n", 1)[1].split("\n\nCurrent question:")[0]
    assert history.splitlines() == [f"{roles[index % 2]}: turn{index:02d}" for index in range(4, 12)]


def _on_event_loop():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def test_ask_reads_and_saves_the_session_off_the_event_loop(client, monkeypatch):
    from backend import main

    session_id = _create_session(client)["id"]
    _add_turn(client, session_id, "user", "Where is the intro?")
    calls = []
    for name in ("get_session", "add_exchange"):
        real = getattr(main.studio, name)

        def recording(*args, _real=real, _name=name, **kwargs):
            calls.append((_name, _on_event_loop()))
            return _real(*args, **kwargs)

        monkeypatch.setattr(main.studio, name, recording)
    question = _ask_capturing(client, monkeypatch, session_id=session_id)
    assert "user: Where is the intro?" in question
    assert calls == [("get_session", False), ("add_exchange", False)]


def test_ask_without_a_key_never_reads_the_session(client, monkeypatch):
    from backend import main

    session_id = _create_session(client)["id"]
    monkeypatch.setattr(main.credentials, "load_gemini_api_key", lambda: None)
    reads = []
    monkeypatch.setattr(main.studio, "get_session", lambda *args, **kwargs: reads.append(args))
    response = client.post("/api/media/ask", data={"question": "Next?", "session_id": session_id})
    assert response.status_code == 400
    assert "Gemini API key" in response.json()["detail"]
    assert reads == []


def test_ask_about_a_missing_session_is_404(client):
    response = client.post("/api/media/ask", data={"question": "Next?", "api_key": "k", "session_id": 999})
    assert response.status_code == 404


def test_ask_without_session_has_no_history_and_mode_is_its_own_field(client, monkeypatch):
    question = _ask_capturing(client, monkeypatch, url="https://youtu.be/dQw4w9WgXcQ", mode="tutorial")
    assert "Studio mode: tutorial" in question
    assert "Recent conversation" not in question


def test_ask_rejects_unknown_mode(client):
    response = client.post(
        "/api/media/ask",
        data={"question": "x", "api_key": "k", "url": "https://youtu.be/dQw4w9WgXcQ", "mode": "bogus"},
    )
    assert response.status_code == 400
