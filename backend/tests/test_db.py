def test_create_and_get_transcript(tmp_db):
    tid = tmp_db.create_transcript(url="https://example.com/v1", title="Test")
    assert isinstance(tid, int)
    row = tmp_db.get_transcript(tid)
    assert row["url"] == "https://example.com/v1"
    assert row["title"] == "Test"
    assert row["status"] == "pending"


def test_update_transcript_text(tmp_db):
    tid = tmp_db.create_transcript(url="https://example.com/v2", title="T2")
    tmp_db.set_transcript_text(tid, text="hello world", segments=[{"start": 0.0, "end": 1.0, "text": "hello world"}], duration=1.0)
    row = tmp_db.get_transcript(tid)
    assert row["text"] == "hello world"
    assert row["status"] == "done"
    assert row["duration"] == 1.0


def test_list_transcripts_newest_first(tmp_db):
    a = tmp_db.create_transcript(url="a", title="A")
    b = tmp_db.create_transcript(url="b", title="B")
    rows = tmp_db.list_transcripts()
    assert [r["id"] for r in rows] == [b, a]


def test_mark_error(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="T")
    tmp_db.mark_error(tid, "boom")
    row = tmp_db.get_transcript(tid)
    assert row["status"] == "error"
    assert row["error"] == "boom"


def test_set_title(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="old title")
    tmp_db.set_title(tid, "new title")
    row = tmp_db.get_transcript(tid)
    assert row["title"] == "new title"


def test_set_phase(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="T")
    tmp_db.set_phase(tid, "downloading")
    assert tmp_db.get_transcript(tid)["phase"] == "downloading"
    tmp_db.set_phase(tid, "transcribing")
    assert tmp_db.get_transcript(tid)["phase"] == "transcribing"


def test_set_transcript_text_clears_phase(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="T")
    tmp_db.set_phase(tid, "transcribing")
    tmp_db.set_transcript_text(tid, text="ok", segments=[], duration=1.0)
    assert tmp_db.get_transcript(tid)["phase"] is None


def test_delete_transcript(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="T")
    assert tmp_db.delete_transcript(tid) is True
    assert tmp_db.get_transcript(tid) is None


def test_delete_transcript_missing_returns_false(tmp_db):
    assert tmp_db.delete_transcript(99999) is False


def test_reset_transcript(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="Keep title")
    tmp_db.set_transcript_text(tid, text="old", segments=[{"start": 0.0, "end": 1.0, "text": "old"}], duration=1.0)
    tmp_db.reset_transcript(tid)
    row = tmp_db.get_transcript(tid)
    assert row["status"] == "pending"
    assert row["title"] == "Keep title"  # title preserved
    assert row["url"] == "u"  # url preserved
    assert row["text"] is None
    assert row["segments"] is None
    assert row["structure"] is None
    assert row["duration"] is None


def test_set_text_only(tmp_db):
    tid = tmp_db.create_transcript(url="u", title="T")
    original_segments = [{"start": 0.0, "end": 1.0, "text": "original"}]
    tmp_db.set_transcript_text(tid, text="original", segments=original_segments, duration=1.0)
    tmp_db.set_text_only(tid, "edited")
    row = tmp_db.get_transcript(tid)
    assert row["text"] == "edited"
    # Segments and duration preserved
    assert row["segments"] == original_segments
    assert row["duration"] == 1.0
    assert row["status"] == "done"
