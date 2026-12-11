"""Blob store interface + driver dispatch.

open_store(url) returns a BlobStore:
  - file:///path  → LocalBlobStore (this phase)
  - s3://bucket?endpoint=...  → S3BlobStore (Phase 1)
"""
from typing import Protocol, runtime_checkable
from urllib.parse import urlparse


@runtime_checkable
class BlobStore(Protocol):
    def put_bytes(self, key: str, data: bytes) -> str: ...
    def get_bytes(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def path_for(self, key: str) -> str:
        """Return an absolute filesystem path for `key` if the driver is
        filesystem-backed; raise NotImplementedError otherwise. Used by
        FastAPI's FileResponse for audio streaming on desktop."""
        ...


_store_cache: dict[str, BlobStore] = {}


def open_store(url: str) -> BlobStore:
    """Resolve a blob store for the given URL, caching by URL string.

    Repeated calls with the same URL return the same instance so the big
    library-list hydrate path doesn't re-parse the URL and re-stat the blob
    root once per transcript.
    """
    if url in _store_cache:
        return _store_cache[url]
    parsed = urlparse(url)
    if parsed.scheme == "file":
        from backend.blob.local import LocalBlobStore
        # urlparse("file:///D:/foo") yields path='/D:/foo' on Windows — strip the leading slash.
        path = parsed.path.lstrip("/") if parsed.path.startswith("/") and len(parsed.path) > 2 and parsed.path[2] == ":" else parsed.path
        store = LocalBlobStore(path)
    elif parsed.scheme == "s3":
        from backend.blob.s3 import S3BlobStore
        from urllib.parse import parse_qs

        qs = parse_qs(parsed.query)
        endpoint = (qs.get("endpoint") or [None])[0]
        access_key = (qs.get("access_key") or [None])[0]
        secret_key = (qs.get("secret_key") or [None])[0]
        region = (qs.get("region") or ["auto"])[0]
        bucket = parsed.netloc
        if not bucket:
            raise ValueError("s3 URL missing bucket (expected s3://BUCKET?…)")
        if not access_key or not secret_key:
            raise ValueError(
                "s3 URL missing access_key / secret_key query params — real "
                "deploys should read these from env; the URL form exists for "
                "explicit configuration and tests."
            )
        store = S3BlobStore(
            endpoint=endpoint,
            bucket=bucket,
            access_key=access_key,
            secret_key=secret_key,
            region=region,
        )
    else:
        raise ValueError(f"unknown blob store scheme: {parsed.scheme!r}")
    _store_cache[url] = store
    return store


def _reset_cache_for_tests():
    """Test helper — clears the per-URL cache. Call this from fixtures that
    change BLOB_URL between tests."""
    _store_cache.clear()
