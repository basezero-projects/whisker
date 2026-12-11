"""SQLite FTS5-backed search driver. Behavior-identical to the former inline
implementation in backend.db.search_transcripts."""
from sqlalchemy import select, text

from backend.models import Tag, TranscriptTag


def _fts_escape(query: str) -> str:
    raw_tokens = [t for t in query.replace('"', " ").split() if t.strip()]
    if not raw_tokens:
        return ""
    parts = []
    for t in raw_tokens:
        safe = t.replace('"', '""')
        parts.append(f'"{safe}"*')
    return " ".join(parts)


def _tags_for_ids(session, ids: list[int]) -> dict[int, list[dict]]:
    if not ids:
        return {}
    rows = session.execute(
        select(TranscriptTag.transcript_id, Tag.id, Tag.name)
        .join(Tag, Tag.id == TranscriptTag.tag_id)
        .where(TranscriptTag.transcript_id.in_(ids))
        .order_by(Tag.name)
    ).all()
    out: dict[int, list[dict]] = {}
    for tid, tag_id, tag_name in rows:
        out.setdefault(tid, []).append({"id": tag_id, "name": tag_name})
    return out


class SQLiteFtsSearch:
    def search(self, session, query: str, limit: int) -> list[dict]:
        match = _fts_escape(query)
        if not match:
            return []
        rows = session.execute(
            text(
                """
                SELECT t.id, t.url, t.title, t.status, t.phase, t.duration, t.created_at,
                       snippet(transcripts_fts, -1, '<mark>', '</mark>', '…', 12) AS snippet,
                       rank
                FROM transcripts_fts
                JOIN transcripts t ON t.id = transcripts_fts.rowid
                WHERE transcripts_fts MATCH :match
                ORDER BY rank
                LIMIT :lim
                """
            ),
            {"match": match, "lim": limit},
        ).mappings().all()
        ids = [r["id"] for r in rows]
        tag_map = _tags_for_ids(session, ids)
        out = []
        for r in rows:
            d = dict(r)
            d["tags"] = tag_map.get(r["id"], [])
            out.append(d)
        return out
