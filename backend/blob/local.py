"""Filesystem-backed blob store. Keys are relative paths under root."""
import os
from pathlib import Path


class LocalBlobStore:
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _full(self, key: str) -> Path:
        # Defend against path traversal: resolve the full path and ensure it
        # stays under root.
        full = (self.root / key).resolve()
        root_resolved = self.root.resolve()
        if root_resolved not in full.parents and full != root_resolved:
            raise ValueError(f"key escapes blob root: {key!r}")
        return full

    def put_bytes(self, key: str, data: bytes) -> str:
        path = self._full(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get_bytes(self, key: str) -> bytes:
        return self._full(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._full(key).exists()

    def delete(self, key: str) -> None:
        path = self._full(key)
        if path.exists():
            os.remove(path)

    def path_for(self, key: str) -> str:
        return str(self._full(key))
