"""Search interface + driver dispatcher.

open_search(database_url) returns a Search driver:
  - sqlite://…      → SQLiteFtsSearch (backend/search/sqlite_fts.py)
  - postgresql://…  → PostgresFtsSearch (backend/search/pg_fts.py)

Drivers implement .search(session, query, limit) -> list[dict] with the same
shape db.search_transcripts() has always returned.
"""
from typing import Protocol, runtime_checkable


@runtime_checkable
class Search(Protocol):
    def search(self, session, query: str, limit: int) -> list[dict]: ...


def open_search(database_url: str) -> Search:
    if database_url.startswith("sqlite"):
        from backend.search.sqlite_fts import SQLiteFtsSearch
        return SQLiteFtsSearch()
    if database_url.startswith("postgresql") or database_url.startswith("postgres"):
        from backend.search.pg_fts import PostgresFtsSearch
        return PostgresFtsSearch()
    raise ValueError(f"unknown database URL scheme: {database_url!r}")
