"""Blob store interface + local driver."""
from pathlib import Path


def test_local_blob_store_writes_and_reads(tmp_path):
    from backend.blob import open_store
    store = open_store(f"file:///{tmp_path.as_posix()}")
    key = store.put_bytes("audio/abc.m4a", b"hello")
    assert key == "audio/abc.m4a"
    assert (tmp_path / "audio" / "abc.m4a").read_bytes() == b"hello"
    assert store.get_bytes(key) == b"hello"


def test_local_blob_store_deletes(tmp_path):
    from backend.blob import open_store
    store = open_store(f"file:///{tmp_path.as_posix()}")
    store.put_bytes("x/y.bin", b"123")
    assert store.exists("x/y.bin")
    store.delete("x/y.bin")
    assert not store.exists("x/y.bin")


def test_local_blob_store_resolves_absolute_path(tmp_path):
    from backend.blob import open_store
    store = open_store(f"file:///{tmp_path.as_posix()}")
    store.put_bytes("a.txt", b"abc")
    path = store.path_for("a.txt")
    assert Path(path).exists()
    assert Path(path).read_bytes() == b"abc"


def test_unknown_scheme_raises():
    import pytest
    from backend.blob import open_store
    with pytest.raises(ValueError):
        open_store("gs://nope")


def test_transcript_blob_key_resolves_to_audio_file(tmp_db, tmp_path, monkeypatch):
    """End-to-end: write a fake audio file, set blob_key, verify get_transcript
    surfaces an absolute audio_path that exists on disk."""
    from backend import config
    from backend.blob import open_store

    # Point BLOB_URL at a temp dir and write a file there.
    blob_root = tmp_path / "blob"
    blob_root.mkdir()
    monkeypatch.setenv("BLOB_URL", f"file:///{blob_root.as_posix()}")
    import importlib
    importlib.reload(config)

    store = open_store(config.BLOB_URL)
    store.put_bytes("clip1.m4a", b"fake-audio-bytes")

    tid = tmp_db.create_transcript(url="u")
    tmp_db.set_blob_key(tid, "clip1.m4a")

    row = tmp_db.get_transcript(tid)
    assert row["blob_key"] == "clip1.m4a"
    assert row["audio_path"] is not None
    assert Path(row["audio_path"]).read_bytes() == b"fake-audio-bytes"
