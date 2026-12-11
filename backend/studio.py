"""Transactional persistence for local Studio sessions."""
import json
from typing import Optional

from sqlalchemy import delete, desc, func, select, text, update

from backend.database import SessionLocal
from backend.models import StudioNote, StudioSession, StudioTurn


def _session_dict(row: StudioSession) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "source_type": row.source_type,
        "source_url": row.source_url,
        "source_label": row.source_label,
        "mode": row.mode,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _turn_dict(row: StudioTurn) -> dict:
    return {
        "id": row.id,
        "session_id": row.session_id,
        "role": row.role,
        "content": row.content,
        "mode": row.mode,
        "timestamps": json.loads(row.timestamps) if row.timestamps else [],
        "playback_seconds": row.playback_seconds,
        "created_at": row.created_at,
    }


def _note_dict(row: StudioNote) -> dict:
    return {
        "id": row.id,
        "session_id": row.session_id,
        "seconds": row.seconds,
        "label": row.label,
        "body": row.body,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def create_session(**values) -> dict:
    with SessionLocal.begin() as session:
        row = StudioSession(**values)
        session.add(row)
        session.flush()
        result = _session_dict(row)
    return result


def list_sessions(limit: int = 100) -> list[dict]:
    with SessionLocal() as session:
        rows = session.execute(
            select(StudioSession)
            .order_by(desc(StudioSession.updated_at), desc(StudioSession.id))
            .limit(limit)
        ).scalars().all()
        return [_session_dict(row) for row in rows]


def get_session(session_id: int, include_children: bool = True) -> Optional[dict]:
    with SessionLocal() as session:
        row = session.get(StudioSession, session_id)
        if row is None:
            return None
        result = _session_dict(row)
        if include_children:
            turns = session.execute(
                select(StudioTurn)
                .where(StudioTurn.session_id == session_id)
                .order_by(StudioTurn.created_at, StudioTurn.id)
            ).scalars().all()
            notes = session.execute(
                select(StudioNote)
                .where(StudioNote.session_id == session_id)
                .order_by(StudioNote.created_at, StudioNote.id)
            ).scalars().all()
            result = {
                "session": result,
                "turns": [_turn_dict(turn) for turn in turns],
                "notes": [_note_dict(note) for note in notes],
            }
        return result


def update_session(session_id: int, **values) -> Optional[dict]:
    with SessionLocal.begin() as session:
        row = session.get(StudioSession, session_id)
        if row is None:
            return None
        for key, value in values.items():
            setattr(row, key, value)
        row.updated_at = func.current_timestamp()
        session.flush()
        result = _session_dict(row)
    return result


def add_turn(session_id: int, **values) -> Optional[dict]:
    with SessionLocal.begin() as session:
        owner = session.get(StudioSession, session_id)
        if owner is None:
            return None
        row = StudioTurn(session_id=session_id, mode=owner.mode, **values)
        session.add(row)
        session.execute(
            update(StudioSession)
            .where(StudioSession.id == session_id)
            .values(updated_at=func.current_timestamp())
        )
        session.flush()
        result = _turn_dict(row)
    return result


def add_exchange(
    session_id: int,
    *,
    question: str,
    answer: str,
    timestamps: list[dict],
    playback_seconds: Optional[float],
) -> bool:
    """Commit one successful user and assistant exchange as one transaction."""
    with SessionLocal.begin() as session:
        owner = session.get(StudioSession, session_id)
        if owner is None:
            return False
        session.add(StudioTurn(
            session_id=session_id,
            role="user",
            content=question,
            mode=owner.mode,
            timestamps="[]",
            playback_seconds=playback_seconds,
        ))
        session.add(StudioTurn(
            session_id=session_id,
            role="assistant",
            content=answer,
            mode=owner.mode,
            timestamps=json.dumps(timestamps),
            playback_seconds=playback_seconds,
        ))
        session.execute(
            update(StudioSession)
            .where(StudioSession.id == session_id)
            .values(updated_at=func.current_timestamp())
        )
    return True


def add_note(session_id: int, **values) -> Optional[dict]:
    with SessionLocal.begin() as session:
        if session.get(StudioSession, session_id) is None:
            return None
        row = StudioNote(session_id=session_id, **values)
        session.add(row)
        session.execute(
            update(StudioSession)
            .where(StudioSession.id == session_id)
            .values(updated_at=func.current_timestamp())
        )
        session.flush()
        result = _note_dict(row)
    return result


def update_note(session_id: int, note_id: int, **values) -> Optional[dict]:
    with SessionLocal.begin() as session:
        row = session.execute(
            select(StudioNote).where(
                StudioNote.id == note_id,
                StudioNote.session_id == session_id,
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        for key, value in values.items():
            setattr(row, key, value)
        row.updated_at = func.current_timestamp()
        session.execute(
            update(StudioSession)
            .where(StudioSession.id == session_id)
            .values(updated_at=func.current_timestamp())
        )
        session.flush()
        result = _note_dict(row)
    return result


def delete_note(session_id: int, note_id: int) -> bool:
    with SessionLocal.begin() as session:
        result = session.execute(
            delete(StudioNote).where(
                StudioNote.id == note_id,
                StudioNote.session_id == session_id,
            )
        )
        if result.rowcount:
            session.execute(
                update(StudioSession)
                .where(StudioSession.id == session_id)
                .values(updated_at=func.current_timestamp())
            )
        return bool(result.rowcount)


def delete_session(session_id: int) -> bool:
    with SessionLocal.begin() as session:
        result = session.execute(delete(StudioSession).where(StudioSession.id == session_id))
        return bool(result.rowcount)


def session_ids() -> set[int]:
    with SessionLocal() as session:
        return set(session.execute(select(StudioSession.id)).scalars().all())


def highest_issued_session_id() -> int:
    """The highest session id the database has given out, 0 before the first."""
    with SessionLocal() as session:
        if session.get_bind().dialect.name == "sqlite":
            # AUTOINCREMENT keeps this mark in sqlite_sequence, and deleting rows never lowers it.
            value = session.execute(
                text("SELECT seq FROM sqlite_sequence WHERE name = 'studio_sessions'")
            ).scalar()
        else:
            # Studio runs on the desktop's SQLite database. Elsewhere the highest live id is used,
            # which can leave a deleted newest session's files behind but never removes too many.
            value = session.execute(select(func.max(StudioSession.id))).scalar()
        return int(value or 0)
