"""SQLite persistence for transcripts, SQLAlchemy-backed with dict return values.

Every function returns dicts (not ORM instances) so callers in
main.py / transcribe.py / mcp_server.py / claude.py stay decoupled from sessions.
"""
import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, text, func, delete, update, desc
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import defer, selectinload

from backend import config
from backend.database import SessionLocal, run_migrations
from backend.models import (
    Transcript,
    Tag,
    TranscriptTag,
    TagRule,
    ClaudeRequest,
    Segment,
)


def _local_org_id(s) -> int:
    from backend.models import Org
    row = s.execute(select(Org.id).where(Org.slug == "local")).scalar_one()
    return row


def init_schema():
    run_migrations()


# ---- Transcript CRUD ---------------------------------------------------------


def create_transcript(url: str, title: Optional[str] = None) -> int:
    with SessionLocal() as s:
        t = Transcript(url=url, title=title, org_id=_local_org_id(s))
        s.add(t)
        s.commit()
        return t.id


# The original signature used `text` as the kwarg; keep it literally.
def set_transcript_text(tid: int, text: str, segments: list, duration: float):
    with SessionLocal() as s:
        s.execute(
            update(Transcript)
            .where(Transcript.id == tid)
            .values(
                text=text,
                segments=json.dumps(segments),  # legacy JSON mirror, kept for now
                duration=duration,
                status="done",
                phase=None,
                progress=None,
                updated_at=func.current_timestamp(),
            )
        )
        # Replace any existing segment rows for this transcript.
        s.execute(delete(Segment).where(Segment.transcript_id == tid))
        for seg in segments:
            start = seg.get("start")
            end = seg.get("end")
            txt = seg.get("text")
            if start is None or end is None or txt is None:
                continue
            s.add(Segment(
                transcript_id=tid,
                start_ms=int(round(start * 1000)),
                end_ms=int(round(end * 1000)),
                text=txt,
            ))
        s.commit()
    try:
        apply_rules_to_transcript(tid)
    except Exception:
        pass


def mark_error(tid: int, error: str):
    with SessionLocal() as s:
        s.execute(
            update(Transcript)
            .where(Transcript.id == tid)
            .values(status="error", error=error, phase=None, progress=None,
                    updated_at=func.current_timestamp())
        )
        s.commit()


def mark_orphaned_pending_as_error() -> int:
    with SessionLocal() as s:
        r = s.execute(
            update(Transcript)
            .where(Transcript.status == "pending")
            .values(
                status="error",
                error="Interrupted — app was closed or crashed during transcription. Retry from the detail view.",
                phase=None,
                progress=None,
                updated_at=func.current_timestamp(),
            )
        )
        s.commit()
        return r.rowcount


def set_blob_key(tid: int, key: str):
    with SessionLocal() as s:
        s.execute(
            update(Transcript).where(Transcript.id == tid).values(
                blob_key=key, updated_at=func.current_timestamp()
            )
        )
        s.commit()


def set_source_path(tid: int, path: str):
    """Record an absolute filesystem path for a dropped-file transcript.

    Dropped files live outside the blob cache, so we keep their absolute path
    in a dedicated column while blob_key stays NULL. That separation lets us
    cleanly distinguish managed cache files (safe to delete) from user-owned
    files we must not touch.
    """
    with SessionLocal() as s:
        s.execute(
            update(Transcript).where(Transcript.id == tid).values(
                source_path=path, updated_at=func.current_timestamp()
            )
        )
        s.commit()


def get_all_blob_keys() -> set[str]:
    with SessionLocal() as s:
        rows = s.execute(
            select(Transcript.blob_key).where(Transcript.blob_key.isnot(None))
        ).all()
        return {r[0] for r in rows if r[0]}


def get_all_source_paths() -> set[str]:
    with SessionLocal() as s:
        rows = s.execute(
            select(Transcript.source_path).where(Transcript.source_path.isnot(None))
        ).all()
        return {r[0] for r in rows if r[0]}


def set_title(tid: int, title: str):
    with SessionLocal() as s:
        s.execute(
            update(Transcript).where(Transcript.id == tid).values(
                title=title, updated_at=func.current_timestamp()
            )
        )
        s.commit()


def set_phase(tid: int, phase: str):
    with SessionLocal() as s:
        s.execute(
            update(Transcript).where(Transcript.id == tid).values(
                phase=phase, updated_at=func.current_timestamp()
            )
        )
        s.commit()


def set_progress(tid: int, pct: Optional[float]):
    with SessionLocal() as s:
        s.execute(
            update(Transcript).where(Transcript.id == tid).values(
                progress=pct, updated_at=func.current_timestamp()
            )
        )
        s.commit()


def delete_transcript(tid: int) -> bool:
    with SessionLocal() as s:
        row = s.get(Transcript, tid)
        if row is None:
            return False
        key = row.blob_key
        source_path = row.source_path
        s.delete(row)
        s.commit()
    # Delete the blob-store file (URL downloads).
    if key:
        from backend import blob as blob_module
        try:
            blob_module.open_store(config.BLOB_URL).delete(key)
        except Exception:
            pass
    if source_path:
        from backend.studio_media import release_transcript_source
        release_transcript_source(source_path)
    return True


def reset_transcript(tid: int):
    with SessionLocal() as s:
        s.execute(
            update(Transcript).where(Transcript.id == tid).values(
                status="pending", phase=None, progress=None, text=None,
                segments=None, duration=None, structure=None, error=None,
                updated_at=func.current_timestamp(),
            )
        )
        s.execute(delete(Segment).where(Segment.transcript_id == tid))
        s.commit()


def set_text_only(tid: int, text: str):
    with SessionLocal() as s:
        s.execute(
            update(Transcript).where(Transcript.id == tid).values(
                text=text, updated_at=func.current_timestamp()
            )
        )
        s.commit()


def get_transcript(tid: int) -> Optional[dict]:
    with SessionLocal() as s:
        row = s.get(Transcript, tid)
        if row is None:
            return None
        return _hydrate_with_tags(s, row)


def list_transcripts(limit: int = 100) -> list[dict]:
    with SessionLocal() as s:
        rows = s.execute(
            select(Transcript)
            .options(
                selectinload(Transcript.tags),
                defer(Transcript.text),
                defer(Transcript.segments),
                defer(Transcript.structure),
            )
            .order_by(desc(Transcript.created_at), desc(Transcript.id))
            .limit(limit)
        ).scalars().all()
        return [_serialize_summary(r) for r in rows]


def _serialize_summary(row: Transcript) -> dict:
    tags = [{"id": t.id, "name": t.name} for t in sorted(row.tags, key=lambda t: t.name.lower())]
    return {
        "id": row.id,
        "url": row.url,
        "title": row.title,
        "status": row.status,
        "phase": row.phase,
        "text": None,
        "segments": None,
        "duration": row.duration,
        "structure": None,
        "error": row.error,
        "blob_key": row.blob_key,
        "source_path": row.source_path,
        "audio_path": None,
        "progress": row.progress,
        "created_at": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
        "updated_at": row.updated_at.strftime("%Y-%m-%d %H:%M:%S") if row.updated_at else None,
        "tags": tags,
    }


def list_errored_transcripts() -> list[dict]:
    with SessionLocal() as s:
        rows = s.execute(
            select(
                Transcript.id,
                Transcript.url,
                Transcript.source_path,
                Transcript.title,
            ).where(Transcript.status == "error")
        ).all()
        return [
            {
                "id": r.id,
                "url": r.url,
                "source_path": r.source_path,
                "title": r.title,
            }
            for r in rows
        ]


def find_by_url(url: str) -> Optional[dict]:
    with SessionLocal() as s:
        row = s.execute(
            select(Transcript)
            .where(Transcript.url == url)
            .order_by(desc(Transcript.created_at))
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            return None
        return _hydrate_with_tags(s, row)


def _hydrate_with_tags(s, row: Transcript) -> dict:
    from backend import blob as blob_module
    tags = [{"id": t.id, "name": t.name} for t in sorted(row.tags, key=lambda t: t.name.lower())]
    seg_rows = s.execute(
        select(Segment).where(Segment.transcript_id == row.id).order_by(Segment.start_ms)
    ).scalars().all()
    if seg_rows:
        segs_out = [
            {"start": r.start_ms / 1000.0, "end": r.end_ms / 1000.0, "text": r.text}
            for r in seg_rows
        ]
    else:
        segs_out = json.loads(row.segments) if row.segments else None

    # Resolve to absolute filesystem path for legacy audio_path callers
    # (audio streaming endpoint, frontend inline player). Two cases:
    #   1. source_path is set — dropped file outside the blob cache, use it
    #      directly if it still exists on disk.
    #   2. blob_key is set — managed cache entry, resolve via store.path_for().
    audio_path_resolved = None
    from pathlib import Path as _Path
    if row.source_path:
        p = _Path(row.source_path)
        if p.is_absolute() and p.exists():
            audio_path_resolved = str(p)
    if audio_path_resolved is None and row.blob_key:
        try:
            store = blob_module.open_store(config.BLOB_URL)
            audio_path_resolved = store.path_for(row.blob_key)
        except Exception:
            audio_path_resolved = None

    d = {
        "id": row.id,
        "url": row.url,
        "title": row.title,
        "status": row.status,
        "phase": row.phase,
        "text": row.text,
        "segments": segs_out,
        "duration": row.duration,
        "structure": json.loads(row.structure) if row.structure else None,
        "error": row.error,
        "blob_key": row.blob_key,
        "source_path": row.source_path,
        "audio_path": audio_path_resolved,  # legacy shape — absolute fs path
        "progress": row.progress,
        "created_at": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else None,
        "updated_at": row.updated_at.strftime("%Y-%m-%d %H:%M:%S") if row.updated_at else None,
        "tags": tags,
    }
    return d


# ---- Search ------------------------------------------------------------------


def search_transcripts(query: str, limit: int = 40) -> list[dict]:
    from backend import config
    from backend.search import open_search

    driver = open_search(config.DATABASE_URL)
    with SessionLocal() as s:
        return driver.search(s, query, limit)


# ---- Tags --------------------------------------------------------------------


def list_tags() -> list[dict]:
    with SessionLocal() as s:
        rows = s.execute(
            text("""
                SELECT t.id, t.name, t.created_at,
                       COUNT(tt.transcript_id) AS transcript_count
                FROM tags t
                LEFT JOIN transcript_tags tt ON tt.tag_id = t.id
                GROUP BY t.id
                ORDER BY LOWER(t.name)
            """)
        ).mappings().all()
        return [dict(r) for r in rows]


def create_tag(name: str) -> dict:
    name = name.strip()
    if not name:
        raise ValueError("tag name cannot be empty")
    with SessionLocal() as s:
        existing = s.execute(
            select(Tag).where(func.lower(Tag.name) == name.lower())
        ).scalar_one_or_none()
        if existing is None:
            s.execute(
                sqlite_insert(Tag)
                .values(name=name, org_id=_local_org_id(s))
                .on_conflict_do_nothing()
            )
            s.commit()
            existing = s.execute(
                select(Tag).where(func.lower(Tag.name) == name.lower())
            ).scalar_one()
        count = s.execute(
            select(func.count(TranscriptTag.transcript_id)).where(
                TranscriptTag.tag_id == existing.id
            )
        ).scalar_one()
        return {
            "id": existing.id,
            "name": existing.name,
            "created_at": existing.created_at.strftime("%Y-%m-%d %H:%M:%S") if existing.created_at else None,
            "transcript_count": int(count or 0),
        }


def delete_tag(tag_id: int) -> bool:
    with SessionLocal() as s:
        r = s.execute(delete(Tag).where(Tag.id == tag_id))
        s.commit()
        return r.rowcount > 0


def set_transcript_tags(transcript_id: int, tag_ids: list[int]):
    with SessionLocal() as s:
        s.execute(delete(TranscriptTag).where(TranscriptTag.transcript_id == transcript_id))
        for tag_id in set(tag_ids):
            s.execute(
                sqlite_insert(TranscriptTag)
                .values(transcript_id=transcript_id, tag_id=tag_id)
                .on_conflict_do_nothing()
            )
        s.commit()


def add_tag_to_transcript(transcript_id: int, tag_id: int) -> None:
    """Attach one tag atomically without clobbering concurrent tag edits."""
    with SessionLocal() as s:
        s.execute(
            sqlite_insert(TranscriptTag)
            .values(transcript_id=transcript_id, tag_id=tag_id)
            .on_conflict_do_nothing()
        )
        s.commit()


# ---- Tag rules ---------------------------------------------------------------


def list_tag_rules() -> list[dict]:
    with SessionLocal() as s:
        rows = s.execute(
            text("""
                SELECT r.id, r.tag_id, r.keyword, r.created_at, t.name AS tag_name
                FROM tag_rules r
                JOIN tags t ON t.id = r.tag_id
                ORDER BY LOWER(t.name), LOWER(r.keyword)
            """)
        ).mappings().all()
        return [dict(r) for r in rows]


def create_tag_rule(tag_id: int, keyword: str) -> dict:
    keyword = keyword.strip()
    if not keyword:
        raise ValueError("keyword cannot be empty")
    with SessionLocal() as s:
        rule = TagRule(tag_id=tag_id, keyword=keyword, org_id=_local_org_id(s))
        s.add(rule)
        s.commit()
        row = s.execute(
            text("""
                SELECT r.id, r.tag_id, r.keyword, r.created_at, t.name AS tag_name
                FROM tag_rules r JOIN tags t ON t.id = r.tag_id WHERE r.id = :rid
            """),
            {"rid": rule.id},
        ).mappings().one()
        return dict(row)


def delete_tag_rule(rule_id: int) -> bool:
    with SessionLocal() as s:
        r = s.execute(delete(TagRule).where(TagRule.id == rule_id))
        s.commit()
        return r.rowcount > 0


def apply_rules_to_transcript(transcript_id: int) -> list[int]:
    with SessionLocal() as s:
        row = s.get(Transcript, transcript_id)
        if row is None:
            return []
        haystack = f"{row.title or ''}\n{row.text or ''}".lower()
        rules = s.execute(select(TagRule)).scalars().all()
        existing = {
            tt.tag_id for tt in s.execute(
                select(TranscriptTag).where(TranscriptTag.transcript_id == transcript_id)
            ).scalars().all()
        }
        added: list[int] = []
        for rule in rules:
            if rule.tag_id in existing:
                continue
            if rule.keyword.lower() in haystack:
                s.execute(
                    sqlite_insert(TranscriptTag)
                    .values(transcript_id=transcript_id, tag_id=rule.tag_id)
                    .on_conflict_do_nothing()
                )
                existing.add(rule.tag_id)
                added.append(rule.tag_id)
        s.commit()
        return added


def apply_rules_to_all() -> dict:
    with SessionLocal() as s:
        ids = s.execute(select(Transcript.id).where(Transcript.status == "done")).scalars().all()
    total_added = 0
    affected = 0
    for tid in ids:
        added = apply_rules_to_transcript(tid)
        if added:
            affected += 1
            total_added += len(added)
    return {
        "transcripts_scanned": len(ids),
        "transcripts_tagged": affected,
        "tag_assignments_added": total_added,
    }


# ---- Claude request log ------------------------------------------------------


def log_claude_request(
    transcript_id: int,
    model: str,
    instruction: str,
    response_text: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_input_tokens: int,
    cache_read_input_tokens: int,
) -> int:
    with SessionLocal() as s:
        row = ClaudeRequest(
            transcript_id=transcript_id,
            model=model,
            instruction=instruction,
            response_text=response_text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
            org_id=_local_org_id(s),
        )
        s.add(row)
        s.commit()
        return row.id


def get_claude_usage_summary() -> dict:
    def _agg(s, since: Optional[datetime] = None) -> dict:
        stmt = select(
            func.count(ClaudeRequest.id).label("n"),
            func.coalesce(func.sum(ClaudeRequest.input_tokens), 0).label("input_tokens"),
            func.coalesce(func.sum(ClaudeRequest.output_tokens), 0).label("output_tokens"),
            func.coalesce(func.sum(ClaudeRequest.cache_creation_input_tokens), 0).label("cache_creation_input_tokens"),
            func.coalesce(func.sum(ClaudeRequest.cache_read_input_tokens), 0).label("cache_read_input_tokens"),
        )
        if since is not None:
            stmt = stmt.where(ClaudeRequest.created_at >= since)
        row = s.execute(stmt).mappings().one()
        return {k: int(v or 0) for k, v in row.items()}

    # SQLite CURRENT_TIMESTAMP stores naive UTC strings; use naive UTC datetimes
    # so SQLAlchemy compares cleanly without timezone suffix drift.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    today_start = datetime(now.year, now.month, now.day)
    threshold_30d = now - timedelta(days=30)
    with SessionLocal() as s:
        return {
            "today": _agg(s, today_start),
            "last_30_days": _agg(s, threshold_30d),
            "all_time": _agg(s),
        }
