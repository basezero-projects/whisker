"""Whisker MCP server: exposes the transcript library to Claude Code.

Tools:
  - list_transcripts(limit, status)        recent library rows
  - search_transcripts(query, limit)       substring match on title + body
  - get_transcript(id, include_segments)   full transcript
  - get_stats()                            counts by status

Runs over stdio. Launch:
    <path-to-whisker>/backend/.venv/Scripts/python.exe -m backend.mcp_server

Reads the same SQLite DB as the desktop app (%APPDATA%\\whisker\\transcripts.db).
"""
from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Literal, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from backend import config


mcp = FastMCP("whisker")

Status = Literal["pending", "done", "error"]


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    # Read-only mode from the MCP side; backend still writes via its own connections.
    conn.execute("PRAGMA query_only = 1")
    return conn


def _row_summary(row: sqlite3.Row) -> dict:
    """Compact projection for list results — no text/segments body."""
    return {
        "id": row["id"],
        "url": row["url"],
        "title": row["title"],
        "status": row["status"],
        "phase": row["phase"],
        "duration_seconds": row["duration"],
        "created_at": row["created_at"],
    }


def _row_full(row: sqlite3.Row, include_segments: bool) -> dict:
    d = _row_summary(row)
    d["text"] = row["text"]
    d["error"] = row["error"]
    if include_segments and row["segments"]:
        d["segments"] = json.loads(row["segments"])
    return d


@mcp.tool(
    annotations={
        "readOnlyHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def list_transcripts(
    limit: Annotated[int, Field(ge=1, le=200, description="Max rows to return (1–200)")] = 20,
    status: Annotated[
        Optional[Status],
        Field(description="Filter by status: 'done', 'pending', 'error'. Omit for all."),
    ] = None,
) -> dict:
    """List transcripts from the Whisker library, newest first.

    Returns compact summaries (id, url, title, status, phase, duration, created_at) —
    no transcript body or segments. Use `get_transcript(id)` to fetch full text.
    """
    with _conn() as c:
        if status:
            rows = c.execute(
                "SELECT * FROM transcripts WHERE status = ? "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM transcripts "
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
        Field(min_length=1, description="Substring to match in title OR transcript body (case-insensitive)."),
    ],
    limit: Annotated[int, Field(ge=1, le=50, description="Max rows to return (1–50)")] = 10,
) -> dict:
    """Search transcripts by substring match in title or body text.

    Returns compact summaries plus a short snippet around the first match per row
    (up to ~160 chars of context). Use `get_transcript(id)` to read the full text.
    """
    # LOWER(...) on both sides instead of COLLATE NOCASE — portable across
    # SQLite and Postgres (the latter has no NOCASE collation).
    q = f"%{query.lower()}%"
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM transcripts "
            "WHERE LOWER(title) LIKE ? OR LOWER(text) LIKE ? "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (q, q, limit),
        ).fetchall()

    results = []
    ql = query.lower()
    for r in rows:
        summary = _row_summary(r)
        snippet = None
        text = r["text"] or ""
        if text:
            idx = text.lower().find(ql)
            if idx >= 0:
                start = max(0, idx - 60)
                end = min(len(text), idx + len(query) + 60)
                prefix = "…" if start > 0 else ""
                suffix = "…" if end < len(text) else ""
                snippet = f"{prefix}{text[start:end].strip()}{suffix}"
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
    with _conn() as c:
        row = c.execute(
            "SELECT * FROM transcripts WHERE id = ?", (id,)
        ).fetchone()
    if row is None:
        raise ValueError(
            f"Transcript id={id} not found. Use list_transcripts() or "
            f"search_transcripts() to find valid ids."
        )
    return _row_full(row, include_segments=include_segments)


@mcp.tool(
    annotations={
        "readOnlyHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def get_stats() -> dict:
    """Summary counts for the transcript library: total rows, counts by status."""
    with _conn() as c:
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
        "db_path": str(config.DB_PATH),
    }


def run() -> None:
    """Entrypoint used by backend.cli `mcp` subcommand."""
    mcp.run()


if __name__ == "__main__":
    run()
