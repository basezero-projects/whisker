"""Dropped-file transcripts store absolute path in source_path, not blob_key."""


def test_set_source_path_and_hydrate(tmp_db, tmp_path):
    # Create a real file
    audio = tmp_path / "my-audio.mp3"
    audio.write_bytes(b"fake")

    tid = tmp_db.create_transcript(url=f"file://{audio.as_posix()}", title="Drop")
    tmp_db.set_source_path(tid, str(audio))

    row = tmp_db.get_transcript(tid)
    assert row["source_path"] == str(audio)
    assert row["blob_key"] is None
    # audio_path should resolve to the absolute path
    assert row["audio_path"] == str(audio)
