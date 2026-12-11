"""Local filesystem blob store interface."""
from typing import Protocol, runtime_checkable
from urllib.parse import urlparse

from backend.blob.local import LocalBlobStore


@runtime_checkable
class BlobStore(Protocol):
    def put_bytes(self, key: str, data: bytes) -> str: ...
    def get_bytes(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def path_for(self, key: str) -> str:
        """Return an absolute filesystem path for `key`."""
        ...


def open_store(url: str) -> BlobStore:
    """Resolve a local filesystem blob store for a `file://` URL."""
    parsed = urlparse(url)
    if parsed.scheme != "file":
        raise ValueError(f"unknown blob store scheme: {parsed.scheme!r}")
    # urlparse("file:///D:/foo") yields path='/D:/foo' on Windows; strip the leading slash.
    path = (
        parsed.path.lstrip("/")
        if parsed.path.startswith("/") and len(parsed.path) > 2 and parsed.path[2] == ":"
        else parsed.path
    )
    return LocalBlobStore(path)
