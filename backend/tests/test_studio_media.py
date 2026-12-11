from backend import config, studio_media
from fastapi.testclient import TestClient


def test_original_survives_reopen_and_transcript_has_its_own_lifetime(tmp_db, monkeypatch):
    from backend.main import app
    from backend import jobqueue

    monkeypatch.setattr(jobqueue, "enqueue", lambda *args: None)
    client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 49000))
    response = client.post("/api/studio/sessions", json={
        "title": "Practice", "source_type": "file", "source_label": "practice.wav", "mode": "tutorial"
    })
    assert response.status_code == 201, response.text
    sid = response.json()["id"]
    url = f"/api/studio/sessions/{sid}"
    try:
        content = b"synthetic-test-fixture"
        def attach(data):
            return client.put(url + "/media", files={"file": ("practice.wav", data, "audio/wav")})
        assert attach(content).is_success
        assert attach(content).is_success
        assert attach(b"different").status_code == 409
        assert client.head(url + "/media").headers["content-length"] == str(len(content))
        part = client.get(url + "/media", headers={"Range": "bytes=3-5"})
        assert (part.status_code, part.content) == (206, content[3:6])
        result = client.post(url + "/transcribe")
        assert result.is_success, result.text
        tid = result.json()["id"]
        assert client.post(url + "/transcribe").json()["id"] == tid
        directory, lease = studio_media._open_lease(sid)
        try:
            assert client.delete(url).is_success
            assert lease.read_bytes() == content
        finally:
            studio_media._close_lease(directory)
        source = config.APP_DATA / "studio-transcripts" / f"{sid}.wav"
        assert source.read_bytes() == content
        assert client.delete(f"/api/transcripts/{tid}").is_success
        assert not source.exists()
    finally:
        client.delete(url)


# ---- helpers for the tests below ----

import asyncio
import io
import os
import threading
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import anyio
import pytest
from fastapi import HTTPException


@pytest.fixture
def file_session(tmp_db):
    from backend import studio
    return studio.create_session(
        title="Practice", source_type="file", source_label="practice.wav", mode="ask"
    )["id"]


@pytest.fixture
def api(tmp_db, monkeypatch):
    from backend import jobqueue
    from backend.main import app
    monkeypatch.setattr(jobqueue, "enqueue", lambda *args: None)
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 49000))


def _originals(sid):
    return sorted(p.name for p in studio_media._folder(sid).iterdir())


def test_concurrent_saves_keep_exactly_one_original(file_session):
    sid = file_session
    same, other = b"A" * 300_000, b"B" * 300_000
    payloads = [same if i % 2 == 0 else other for i in range(24)]

    def save(data):
        try:
            return data, studio_media._save(sid, "take.wav", io.BytesIO(data))
        except HTTPException as exc:
            return data, exc.status_code

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(save, payloads))

    assert _originals(sid) == ["original.wav"]
    winner = (studio_media._folder(sid) / "original.wav").read_bytes()
    assert winner in (same, other)
    for data, outcome in results:
        if data == winner:
            assert outcome == {"stored": True, "size": len(data)}
        else:
            assert outcome == 409


def test_lock_is_free_while_the_existing_original_is_hashed(file_session, monkeypatch):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"first"))
    hashing, release = threading.Event(), threading.Event()
    real_hash = studio_media._hash_file

    def slow_hash(path):
        hashing.set()
        assert release.wait(5)
        return real_hash(path)

    monkeypatch.setattr(studio_media, "_hash_file", slow_hash)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(studio_media._save, sid, "take.wav", io.BytesIO(b"first"))
        assert hashing.wait(5)
        got_lock = studio_media._lock.acquire(timeout=1)
        if got_lock:
            studio_media._lock.release()
        release.set()
        assert future.result(5) == {"stored": True, "size": 5}
    assert got_lock


def test_original_replaced_during_hashing_is_hashed_again(file_session, monkeypatch):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"first"))
    original = studio_media._folder(sid) / "original.wav"
    real_hash = studio_media._hash_file
    calls = []

    def hash_then_replace(path):
        digest = real_hash(path)
        calls.append(digest)
        if len(calls) == 1:
            path.unlink()
            path.write_bytes(b"second!")
        return digest

    monkeypatch.setattr(studio_media, "_hash_file", hash_then_replace)
    with pytest.raises(HTTPException) as caught:
        studio_media._save(sid, "take.wav", io.BytesIO(b"first"))
    assert caught.value.status_code == 409
    assert len(calls) == 2
    assert original.read_bytes() == b"second!"
    assert _originals(sid) == ["original.wav"]


def _locked(*_args, **_kwargs):
    raise PermissionError(13, "in use", None, 32)


def test_delete_session_succeeds_when_the_original_is_in_use(api, file_session, monkeypatch):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    with monkeypatch.context() as patched:
        patched.setattr(Path, "unlink", _locked)
        assert api.delete(f"/api/studio/sessions/{sid}").status_code == 204
    assert api.get(f"/api/studio/sessions/{sid}").status_code == 404
    assert (studio_media._folder(sid) / "original.wav").exists()


def test_delete_transcript_succeeds_when_the_copy_is_in_use(api, file_session, monkeypatch):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    tid = api.post(f"/api/studio/sessions/{sid}/transcribe").json()["id"]
    with monkeypatch.context() as patched:
        patched.setattr(Path, "unlink", _locked)
        assert api.delete(f"/api/transcripts/{tid}").is_success
    assert db_has_no_transcript(tid)


def db_has_no_transcript(tid):
    from backend import db
    return db.get_transcript(tid) is None


@pytest.mark.parametrize("fail_cleanup", [False, True])
async def test_lease_returns_the_answer_and_survives_cleanup_failure(file_session, monkeypatch, fail_cleanup):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    if fail_cleanup:
        monkeypatch.setattr(studio_media.tempfile.TemporaryDirectory, "cleanup", _locked)
    async with studio_media.leased_original(sid) as lease:
        assert lease.read_bytes() == b"audio"
        assert lease.parent.name.startswith(studio_media._LEASE_PREFIX)
        lease_dir = lease.parent
    if not fail_cleanup:
        assert not lease_dir.exists()


async def test_lease_cleanup_failure_does_not_replace_the_real_error(file_session, monkeypatch):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    monkeypatch.setattr(studio_media.tempfile.TemporaryDirectory, "cleanup", _locked)
    with pytest.raises(RuntimeError, match="upload failed"):
        async with studio_media.leased_original(sid):
            raise RuntimeError("upload failed")


async def test_lease_does_not_block_the_event_loop_while_the_lock_is_held(file_session):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    held, release = threading.Event(), threading.Event()

    def hold():
        with studio_media._lock:
            held.set()
            release.wait(5)

    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.01)

    async def read_lease():
        async with studio_media.leased_original(sid) as link:
            return link.read_bytes()

    holder = threading.Thread(target=hold)
    holder.start()
    ticking = asyncio.create_task(ticker())
    leasing = None
    try:
        assert held.wait(5)
        leasing = asyncio.create_task(read_lease())
        await asyncio.sleep(0.2)
        assert ticks > 5 and not leasing.done()
    finally:
        # A failed check must not leave the holder thread or either task running.
        release.set()
        holder.join(5)
        ticking.cancel()
        await asyncio.wait([ticking] + ([leasing] if leasing else []))
    assert leasing.result() == b"audio"
    assert not list(config.APP_DATA.glob(studio_media._LEASE_PREFIX + "*"))


async def test_cancelled_request_still_removes_its_lease(file_session, monkeypatch):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    closed = []
    real_close = studio_media._close_lease

    def close(directory):
        closed.append(directory.name)
        real_close(directory)

    monkeypatch.setattr(studio_media, "_close_lease", close)
    leased = anyio.Event()

    async def ask():
        async with studio_media.leased_original(sid):
            leased.set()
            await anyio.sleep_forever()

    async with anyio.create_task_group() as group:
        group.start_soon(ask)
        await leased.wait()
        # What Starlette does to a request whose connection the app dropped.
        group.cancel_scope.cancel()

    assert len(closed) == 1
    assert not list(config.APP_DATA.glob(studio_media._LEASE_PREFIX + "*"))


def test_failed_transcription_can_be_restarted(api, file_session, monkeypatch):
    from backend import db, jobqueue, visual_export
    from backend.jobqueue import inproc
    jobs = []
    monkeypatch.setattr(jobqueue, "enqueue", lambda *args: jobs.append(args))
    cleared = []
    monkeypatch.setattr(visual_export, "delete_visuals", cleared.append)
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    first = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    # The job used its last attempt, so nothing will retry this transcript.
    jid = inproc.enqueue("transcribe.file", {"transcript_id": first["id"]})
    inproc._claim_next_queued()
    inproc._finish(jid, status="error", error="boom")
    db.mark_error(first["id"], "boom")
    second = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    assert second["duplicate"] is False and second["status"] == "pending"
    assert len(jobs) == 2
    assert cleared == [first["id"]]
    assert db.get_transcript(second["id"])["status"] == "pending"
    assert (config.APP_DATA / "studio-transcripts" / f"{sid}.wav").read_bytes() == b"audio"


@pytest.mark.parametrize("claimed", [False, True], ids=["queued", "running"])
def test_failed_attempt_with_a_live_job_stays_a_duplicate(api, file_session, claimed):
    from backend import db
    from backend.jobqueue import inproc
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    first = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    # The route's enqueue is stubbed, so the job row is added here.
    inproc.enqueue("transcribe.file", {"transcript_id": first["id"]})
    if claimed:
        inproc._claim_next_queued()
    # Every failed attempt marks the transcript as failed, even one the queue will retry.
    db.mark_error(first["id"], "attempt 1 failed")
    again = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    assert again == {"id": first["id"], "status": "error", "duplicate": True}
    assert db.get_transcript(first["id"])["status"] == "error"


def test_transcript_row_names_the_copy_before_it_is_linked(api, file_session, monkeypatch):
    from backend import db
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    real_link = os.link
    named = []

    def link(source, target):
        stored = {os.path.normcase(path) for path in db.get_all_source_paths()}
        named.append(os.path.normcase(str(target)) in stored)
        real_link(source, target)

    monkeypatch.setattr(studio_media.os, "link", link)
    assert api.post(f"/api/studio/sessions/{sid}/transcribe").is_success
    assert named == [True]


def test_failed_enqueue_leaves_no_row_and_no_copy(api, file_session, monkeypatch):
    from backend import db, jobqueue
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))

    def refuse(*_args):
        raise RuntimeError("queue is down")

    monkeypatch.setattr(jobqueue, "enqueue", refuse)
    with pytest.raises(RuntimeError, match="queue is down"):
        api.post(f"/api/studio/sessions/{sid}/transcribe")
    copy = config.APP_DATA / "studio-transcripts" / f"{sid}.wav"
    assert not copy.exists()
    assert db.find_by_url("file://" + copy.as_posix()) is None


def test_pending_transcription_stays_a_duplicate(api, file_session):
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    first = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    again = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    assert again == {"id": first["id"], "status": "pending", "duplicate": True}


def test_done_transcription_stays_a_duplicate(api, file_session):
    from backend import db
    sid = file_session
    studio_media._save(sid, "take.wav", io.BytesIO(b"audio"))
    first = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    db.set_transcript_text(first["id"], text="hi", segments=[], duration=1.0)
    again = api.post(f"/api/studio/sessions/{sid}/transcribe").json()
    assert again["duplicate"] is True and again["id"] == first["id"]


# ---- startup sweep ----

def _make_sessions(count):
    from backend import studio
    return [studio.create_session(title=str(i), source_type="file", source_label="a.wav", mode="ask")["id"]
            for i in range(count)]


def _age(path, hours=7):
    old = time.time() - hours * 60 * 60
    os.utime(path, (old, old))


def _referenced_copy(sid, stored=None):
    from backend import db
    copies = config.APP_DATA / "studio-transcripts"
    copies.mkdir(exist_ok=True)
    copy = copies / f"{sid}.wav"
    copy.write_bytes(b"live")
    tid = db.create_transcript(url="file://" + copy.as_posix(), title="t")
    db.set_source_path(tid, stored or str(copy))
    return copy


def test_sweep_removes_leftovers_and_keeps_live_files(tmp_db, tmp_path, monkeypatch):
    from backend import db
    temp = tmp_path / "systemp"
    temp.mkdir()
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(temp))
    first, second, third = _make_sessions(3)
    studio_media._save(first, "a.wav", io.BytesIO(b"keep"))
    app = config.APP_DATA
    # leases
    (app / "studio-lease-abc").mkdir()
    (app / "studio-lease-abc" / "original.wav").write_bytes(b"x")
    # partial upload inside a live session folder
    partial = studio_media._folder(second)
    partial.mkdir(parents=True)
    (partial / "tmp123.upload").write_bytes(b"x")
    # transcript copies
    copies = app / "studio-transcripts"
    copies.mkdir()
    referenced = copies / f"{first}.wav"
    referenced.write_bytes(b"live")
    tid = db.create_transcript(url="file://" + referenced.as_posix(), title="t")
    db.set_source_path(tid, str(referenced))
    # temp leftovers
    (temp / "whisker-media-zz.mp3").write_bytes(b"x")
    (temp / "other.txt").write_bytes(b"x")
    for leftover in (app / "studio-lease-abc", partial / "tmp123.upload",
                     temp / "whisker-media-zz.mp3", temp / "other.txt"):
        _age(leftover)

    studio_media.sweep_leftovers()

    assert not (app / "studio-lease-abc").exists()
    assert not (partial / "tmp123.upload").exists()
    assert (studio_media._folder(first) / "original.wav").read_bytes() == b"keep"
    assert referenced.exists()
    assert (temp / "other.txt").exists() and not (temp / "whisker-media-zz.mp3").exists()


def test_sweep_keeps_fresh_leftovers_another_engine_may_be_using(tmp_db, tmp_path, monkeypatch):
    temp = tmp_path / "systemp"
    temp.mkdir()
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(temp))
    (sid,) = _make_sessions(1)
    lease = config.APP_DATA / "studio-lease-live"
    lease.mkdir()
    link = lease / "original.wav"
    link.write_bytes(b"x")
    # A lease links the original, so the file inside carries the upload's old time.
    _age(link)
    partial = studio_media._folder(sid)
    partial.mkdir(parents=True)
    (partial / "tmp456.upload").write_bytes(b"x")
    (temp / "whisker-media-live.mp3").write_bytes(b"x")

    studio_media.sweep_leftovers()

    assert link.exists()
    assert (partial / "tmp456.upload").exists()
    assert (temp / "whisker-media-live.mp3").exists()


def test_sweep_removes_deleted_session_folders_below_the_newest(tmp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    kept, doomed, newest = _make_sessions(3)
    for sid in (kept, doomed):
        studio_media._save(sid, "a.wav", io.BytesIO(b"bytes"))
    copies = config.APP_DATA / "studio-transcripts"
    copies.mkdir()
    orphan_copy = copies / f"{doomed}.wav"
    orphan_copy.write_bytes(b"orphan")
    from backend import studio
    studio.delete_session(doomed)
    studio_media.sweep_leftovers()
    assert not studio_media._folder(doomed).exists()
    assert not orphan_copy.exists()
    assert (studio_media._folder(kept) / "original.wav").exists()


def test_sweep_keeps_originals_when_no_session_was_ever_issued(tmp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    folder = studio_media._folder(5)
    folder.mkdir(parents=True)
    (folder / "original.wav").write_bytes(b"precious")
    copies = config.APP_DATA / "studio-transcripts"
    copies.mkdir()
    os.link(folder / "original.wav", copies / "5.wav")
    studio_media.sweep_leftovers()
    assert (folder / "original.wav").read_bytes() == b"precious"
    # Nothing names the copy, and removing a link to a kept original loses nothing.
    assert not (copies / "5.wav").exists()


def test_sweep_keeps_ids_above_the_highest_issued_id(tmp_db, tmp_path, monkeypatch):
    from backend import studio
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    first, second = _make_sessions(2)
    studio.delete_session(second)
    ahead = studio_media._folder(second + 5)
    ahead.mkdir(parents=True)
    (ahead / "original.wav").write_bytes(b"x")
    studio_media.sweep_leftovers()
    assert (ahead / "original.wav").exists()


def test_sweep_survives_files_it_cannot_remove(tmp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    (config.APP_DATA / "studio-lease-stuck").mkdir()
    (config.APP_DATA / "studio-lease-stuck" / "original.wav").write_bytes(b"x")
    _age(config.APP_DATA / "studio-lease-stuck")
    monkeypatch.setattr(studio_media.shutil, "rmtree", _locked)
    studio_media.sweep_leftovers()
    assert (config.APP_DATA / "studio-lease-stuck").exists()


def test_sweep_removes_the_newest_session_once_it_is_deleted(tmp_db, tmp_path, monkeypatch):
    from backend import studio
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    kept, newest = _make_sessions(2)
    for sid in (kept, newest):
        studio_media._save(sid, "a.wav", io.BytesIO(b"bytes"))
    # The row went away but the folder stayed (in use, or the engine was killed first).
    studio.delete_session(newest)
    studio_media.sweep_leftovers()
    assert not studio_media._folder(newest).exists()
    assert (studio_media._folder(kept) / "original.wav").exists()


def test_sweep_removes_folders_when_every_session_is_deleted(tmp_db, tmp_path, monkeypatch):
    from backend import studio
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    sessions = _make_sessions(2)
    for sid in sessions:
        studio_media._save(sid, "a.wav", io.BytesIO(b"bytes"))
        studio.delete_session(sid)
    studio_media.sweep_leftovers()
    assert not any(studio_media._folder(sid).exists() for sid in sessions)


def test_sweep_keeps_a_copy_whose_transcript_outlived_its_session(tmp_db, tmp_path, monkeypatch):
    from backend import studio
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    doomed, _newest = _make_sessions(2)
    copy = _referenced_copy(doomed)
    studio.delete_session(doomed)
    studio_media.sweep_leftovers()
    assert copy.read_bytes() == b"live"


@pytest.mark.skipif(os.name != "nt", reason="only Windows paths ignore case")
def test_sweep_matches_copies_whatever_the_case_of_the_stored_path(tmp_db, tmp_path, monkeypatch):
    from backend import studio
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    doomed, _newest = _make_sessions(2)
    stored = str(config.APP_DATA / "studio-transcripts" / f"{doomed}.wav").upper()
    copy = _referenced_copy(doomed, stored=stored)
    studio.delete_session(doomed)
    studio_media.sweep_leftovers()
    assert copy.read_bytes() == b"live"


def test_sweep_removes_an_unreferenced_copy_of_a_live_session(tmp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(studio_media.tempfile, "gettempdir", lambda: str(tmp_path / "t"))
    (sid,) = _make_sessions(1)
    studio_media._save(sid, "a.wav", io.BytesIO(b"bytes"))
    copies = config.APP_DATA / "studio-transcripts"
    copies.mkdir()
    # Its transcript was deleted while the copy was still open.
    stray = copies / f"{sid}.wav"
    os.link(studio_media._folder(sid) / "original.wav", stray)
    studio_media.sweep_leftovers()
    assert not stray.exists()
    assert (studio_media._folder(sid) / "original.wav").read_bytes() == b"bytes"
