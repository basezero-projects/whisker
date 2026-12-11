"""Postgres tsvector + pg_trgm search driver. Full implementation lands in
Phase 2 when the gateway introduces a Postgres-backed deployment. For now this
stub raises NotImplementedError so the Phase 1 Docker image refuses to start
against Postgres with a clear error instead of silently returning empty
search results."""


class PostgresFtsSearch:
    def search(self, session, query: str, limit: int) -> list[dict]:
        raise NotImplementedError(
            "Postgres FTS lands in Phase 2. Use sqlite:// for now or disable "
            "search in the client."
        )
