"""Search interface backed by SQLite FTS5."""
from typing import Protocol, runtime_checkable

from backend.search.sqlite_fts import SQLiteFtsSearch


@runtime_checkable
class Search(Protocol):
    def search(self, session, query: str, limit: int) -> list[dict]: ...


def open_search(database_url: str) -> Search:
    if database_url.startswith("sqlite"):
        return SQLiteFtsSearch()
    raise ValueError(f"unknown database URL scheme: {database_url!r}")
