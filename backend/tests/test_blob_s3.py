"""Tests for backend/blob/s3.py.

Skipped unless a MinIO / S3 endpoint is reachable. Set these env vars in CI or
in the dev shell to enable:

  WHISKER_TEST_S3_ENDPOINT=http://127.0.0.1:9000
  WHISKER_TEST_S3_ACCESS_KEY=minioadmin
  WHISKER_TEST_S3_SECRET_KEY=minioadmin
  WHISKER_TEST_S3_BUCKET=whisker-test

docker-compose.yml spins up a suitable MinIO by default on port 9000.
"""
import os
import uuid

import pytest


def _env(name: str) -> str | None:
    return os.environ.get(name) or None


_endpoint = _env("WHISKER_TEST_S3_ENDPOINT")
_bucket = _env("WHISKER_TEST_S3_BUCKET")
_ak = _env("WHISKER_TEST_S3_ACCESS_KEY")
_sk = _env("WHISKER_TEST_S3_SECRET_KEY")


requires_s3 = pytest.mark.skipif(
    not (_endpoint and _bucket and _ak and _sk),
    reason="MinIO/S3 env not configured — set WHISKER_TEST_S3_* to run",
)


@pytest.fixture
def s3_store():
    from backend.blob.s3 import S3BlobStore

    return S3BlobStore(
        endpoint=_endpoint,
        bucket=_bucket,
        access_key=_ak,
        secret_key=_sk,
        region="us-east-1",
    )


@requires_s3
def test_put_and_get_bytes_roundtrip(s3_store):
    key = f"test/{uuid.uuid4()}.bin"
    payload = b"\x00\x01\x02whisker\xff"
    s3_store.put_bytes(key, payload)
    try:
        assert s3_store.exists(key) is True
        assert s3_store.get_bytes(key) == payload
    finally:
        s3_store.delete(key)


@requires_s3
def test_exists_false_for_missing_key(s3_store):
    assert s3_store.exists(f"test/missing-{uuid.uuid4()}.bin") is False


@requires_s3
def test_delete_is_idempotent(s3_store):
    key = f"test/{uuid.uuid4()}.bin"
    s3_store.delete(key)  # does not raise


@requires_s3
def test_path_for_raises_not_implemented(s3_store):
    with pytest.raises(NotImplementedError):
        s3_store.path_for("anything")


def test_open_store_dispatches_s3_scheme():
    """URL dispatch works without needing MinIO — just constructs the driver."""
    from backend import blob as blob_mod

    url = "s3://whisker-test?endpoint=http://127.0.0.1:9000&access_key=a&secret_key=b&region=us-east-1"
    try:
        store = blob_mod.open_store(url)
    finally:
        blob_mod._reset_cache_for_tests()

    from backend.blob.s3 import S3BlobStore
    assert isinstance(store, S3BlobStore)
