"""Whisker MCP server: exposes the transcript library to Claude Code.

Tools:
  - list_transcripts(limit, status)        recent library rows
  - search_transcripts(query, limit)       FTS5 / substring match on title + body
  - get_transcript(id, include_segments)   full transcript
  - get_stats()                            counts by status

Runs over stdio. Launch:
    <path-to-whisker>/backend/.venv/Scripts/python.exe -m backend.mcp_server

Reads the same SQLite DB as the desktop app.
"""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from typing import Annotated, Literal, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import Field
from sqlalchemy.engine import make_url

from backend import config


mcp = FastMCP("whisker")

Status = Literal["pending", "done", "error"]


def _resolve_db_path() -> Path:
    """Resolve the active SQLite file from DATABASE_URL, falling back to config.DB_PATH."""
    url = config.DATABASE_URL
    if url.startswith("sqlite"):
        try:
            db_file = make_url(url).database
            if db_file and db_file != ":memory:":
                return Path(db_file)
        except Exception:
            pass
    return config.DB_PATH


def _db_exists() -> bool:
    return _resolve_db_path().exists()


def _conn() -> sqlite3.Connection:
    db_path = _resolve_db_path()
    if not db_path.exists():
        raise FileNotFoundError(
            f"Whisker database not found at {db_path}. Start Whisker once to create it."
        )
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = 1")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _row_summary(row: sqlite3.Row) -> dict:
    """Compact projection for list results (no text/segments body)."""
    return {
        "id": row["id"],
        "url": row["url"],
        "title": row["title"],
        "status": row["status"],
        "phase": row["phase"],
        "duration_seconds": row["duration"],
        "created_at": row["created_at"],
    }


def _load_segments(conn: sqlite3.Connection, row: sqlite3.Row) -> Optional[list[dict]]:
    seg_rows = conn.execute(
        "SELECT start_ms, end_ms, text FROM segments WHERE transcript_id = ? ORDER BY start_ms",
        (row["id"],),
    ).fetchall()
    if seg_rows:
        return [
            {
                "start": r["start_ms"] / 1000.0,
                "end": r["end_ms"] / 1000.0,
                "text": r["text"],
            }
            for r in seg_rows
        ]
    raw_segments = row["segments"]
    if not raw_segments:
        return None
    try:
        parsed = json.loads(raw_segments)
        return parsed if isinstance(parsed, list) else None
    except json.JSONDecodeError:
        return None


def _row_full(conn: sqlite3.Connection, row: sqlite3.Row, include_segments: bool) -> dict:
    d = _row_summary(row)
    d["text"] = row["text"]
    d["error"] = row["error"]
    if include_segments:
        segs = _load_segments(conn, row)
        if segs is not None:
            d["segments"] = segs
    return d


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_snippet(text: str, query: str) -> Optional[str]:
    if not text:
        return None
    idx = text.lower().find(query.lower())
    if idx < 0:
        return text[:160].strip() + ("..." if len(text) > 160 else "")
    start = max(0, idx - 60)
    end = min(len(text), idx + len(query) + 60)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


@mcp.tool(
    annotations={
        "readOnlyHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def list_transcripts(
    limit: Annotated[int, Field(ge=1, le=200, description="Max rows to return (1 to 200)")] = 20,
    status: Annotated[
        Optional[Status],
        Field(description="Filter by status: 'done', 'pending', 'error'. Omit for all."),
    ] = None,
) -> dict:
    """List transcripts from the Whisker library, newest first.

    Returns compact summaries (id, url, title, status, phase, duration, created_at)
    without transcript body or segments. Use `get_transcript(id)` to fetch full text.
    """
    if not _db_exists():
        return {"count": 0, "transcripts": []}
    with closing(_conn()) as c:
        if status:
            rows = c.execute(
                "SELECT id, url, title, status, phase, duration, created_at FROM transcripts "
                "WHERE status = ? ORDER BY created_at DESC, id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT id, url, title, status, phase, duration, created_at FROM transcripts "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return {"count": len(rows), "transcripts": [_row_summary(r) for r in rows]}


@mcp.tool(
    annotations={
        "readOnlyHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def search_transcripts(
    query: Annotated[
        str,
        Field(min_length=1, description="Query to match in title or transcript body (case-insensitive)."),
    ],
    limit: Annotated[int, Field(ge=1, le=50, description="Max rows to return (1 to 50)")] = 10,
) -> dict:
    """Search transcripts using the FTS5 index (falling back to escaped substring search).

    Returns compact summaries plus a short snippet around the first match per row.
    Use `get_transcript(id)` to read the full text.
    """
    if not _db_exists():
        return {"query": query, "count": 0, "results": []}

    clean_q = query.strip()
    if not clean_q:
        return {"query": query, "count": 0, "results": []}

    fts_tokens = [tok.replace('"', "") for tok in clean_q.split() if tok.replace('"', "")]
    fts_expr = " ".join(f'"{tok}"*' for tok in fts_tokens)

    rows = []
    with closing(_conn()) as c:
        used_fts = False
        if fts_expr:
            try:
                rows = c.execute(
                    "SELECT t.id, t.url, t.title, t.status, t.phase, t.duration, t.created_at, t.text, "
                    "snippet(transcripts_fts, 1, '', '', '...', 24) AS fts_snippet "
                    "FROM transcripts_fts "
                    "JOIN transcripts t ON t.id = transcripts_fts.rowid "
                    "WHERE transcripts_fts MATCH ? "
                    "ORDER BY bm25(transcripts_fts, 5.0, 1.0), t.created_at DESC "
                    "LIMIT ?",
                    (fts_expr, limit),
                ).fetchall()
                used_fts = True
            except sqlite3.OperationalError:
                used_fts = False

        if not used_fts:
            escaped = f"%{_escape_like(clean_q.lower())}%"
            rows = c.execute(
                "SELECT id, url, title, status, phase, duration, created_at, text "
                "FROM transcripts "
                "WHERE LOWER(COALESCE(title, '')) LIKE ? ESCAPE '\\' "
                "   OR LOWER(COALESCE(text, '')) LIKE ? ESCAPE '\\' "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (escaped, escaped, limit),
            ).fetchall()

    results = []
    for r in rows:
        summary = _row_summary(r)
        snippet = None
        if "fts_snippet" in r.keys() and r["fts_snippet"]:
            snippet = r["fts_snippet"].strip()
        if not snippet:
            snippet = _build_snippet(r["text"] or "", clean_q)
        summary["snippet"] = snippet
        results.append(summary)

    return {"query": query, "count": len(results), "results": results}


@mcp.tool(
    annotations={
        "readOnlyHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def get_transcript(
    id: Annotated[int, Field(ge=1, description="Transcript id from list_transcripts/search_transcripts")],
    include_segments: Annotated[
        bool,
        Field(description="If true, include timestamped segments (much larger response). Default false."),
    ] = False,
) -> dict:
    """Fetch a single transcript by id, including the full text.

    Returns title, url, status, duration, text body, and optionally the list of
    timestamped segments `[{start, end, text}, ...]` when `include_segments=true`.
    Raises if the id is not found.
    """
    with closing(_conn()) as c:
        row = c.execute(
            "SELECT * FROM transcripts WHERE id = ?", (id,)
        ).fetchone()
        if row is None:
            raise ValueError(
                f"Transcript id={id} not found. Use list_transcripts() or "
                f"search_transcripts() to find valid ids."
            )
        return _row_full(c, row, include_segments=include_segments)


@mcp.tool(
    annotations={
        "readOnlyHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def get_stats() -> dict:
    """Summary counts for the transcript library: total rows, counts by status."""
    if not _db_exists():
        return {
            "total": 0,
            "done": 0,
            "pending": 0,
            "error": 0,
            "db_path": str(_resolve_db_path()),
        }
    with closing(_conn()) as c:
        rows = c.execute(
            "SELECT status, COUNT(*) AS n FROM transcripts GROUP BY status"
        ).fetchall()
        total = c.execute("SELECT COUNT(*) AS n FROM transcripts").fetchone()["n"]
    by_status = {r["status"]: r["n"] for r in rows}
    return {
        "total": total,
        "done": by_status.get("done", 0),
        "pending": by_status.get("pending", 0),
        "error": by_status.get("error", 0),
        "db_path": str(_resolve_db_path()),
    }


def run() -> None:
    """Entrypoint used by backend.cli `mcp` subcommand."""
    mcp.run()


if __name__ == "__main__":
    run()
