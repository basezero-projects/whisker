"""Test that successful job completion triggers a usage callback."""


def test_usage_callback_invoked_on_success(monkeypatch, tmp_db):
    monkeypatch.setenv("WHISKER_GATEWAY_URL", "http://gw.example.com")
    monkeypatch.setenv("WHISKER_INTERNAL_SECRET", "test-secret")

    import importlib
    from backend import main
    importlib.reload(main)

    captured = []
    def fake_post(org_id, event_type, quantity, metadata=None):
        captured.append({"org": org_id, "event": event_type, "qty": quantity, "meta": metadata})

    monkeypatch.setattr(main, "_post_usage_event", fake_post)

    def fake_handler(payload):
        return {"transcript_id": payload["transcript_id"], "duration": 120}

    wrapped = main._wrap_handler(fake_handler)
    out = wrapped({"transcript_id": 1, "org_id": "11111111-1111-1111-1111-111111111111"})

    assert out["transcript_id"] == 1
    assert len(captured) == 1
    assert captured[0]["event"] == "transcription.completed"
    assert captured[0]["qty"] == 120
    assert captured[0]["org"] == "11111111-1111-1111-1111-111111111111"


def test_usage_callback_no_op_without_gateway(monkeypatch, tmp_db):
    monkeypatch.delenv("WHISKER_GATEWAY_URL", raising=False)

    import importlib
    from backend import main
    importlib.reload(main)

    # Calling _post_usage_event directly with no gateway env should silently no-op.
    main._post_usage_event(
        org_id="x",
        event_type="transcription.completed",
        quantity=10,
    )  # must not raise
