"""Local-only API routes for persistent Studio sessions."""
import json
import math
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from backend import studio


router = APIRouter(prefix="/api/studio", tags=["studio"])


class CreateSessionRequest(BaseModel):
    title: str
    source_type: Literal["youtube", "file"]
    source_url: Optional[str] = None
    source_label: str
    mode: Literal["music", "tutorial", "transcribe", "ask"] = "ask"


class UpdateSessionRequest(BaseModel):
    title: Optional[str] = None
    source_label: Optional[str] = None
    mode: Optional[Literal["music", "tutorial", "transcribe", "ask"]] = None


class TimestampItem(BaseModel):
    seconds: float
    label: str


class CreateTurnRequest(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    timestamps: list[TimestampItem] = Field(default_factory=list)
    playback_seconds: Optional[float] = None


class CreateNoteRequest(BaseModel):
    seconds: float
    label: str
    body: str


class UpdateNoteRequest(BaseModel):
    seconds: Optional[float] = None
    label: Optional[str] = None
    body: Optional[str] = None


def _required_text(value: str, field: str, limit: int) -> str:
    clean = value.strip()
    if not clean:
        raise HTTPException(400, f"{field} is required")
    if len(clean) > limit:
        raise HTTPException(400, f"{field} must be {limit:,} characters or fewer")
    return clean


def _seconds(value: Optional[float], field: str) -> Optional[float]:
    if value is not None and (not math.isfinite(value) or value < 0 or value > 86_400):
        raise HTTPException(400, f"{field} must be between 0 and 86,400 seconds")
    return value


@router.get("/sessions")
def list_sessions(limit: int = Query(100, ge=1, le=500)):
    return studio.list_sessions(limit)


@router.post("/sessions", status_code=201)
def create_session(req: CreateSessionRequest):
    source_url = (req.source_url or "").strip() or None
    if source_url and len(source_url) > 2_048:
        raise HTTPException(400, "source_url is too long")
    if req.source_type == "youtube" and source_url is None:
        raise HTTPException(400, "source_url is required for a YouTube session")
    if req.source_type == "youtube":
        from backend.gemini_media import GeminiMediaError, _youtube_url
        try:
            source_url = _youtube_url(source_url)
        except GeminiMediaError as exc:
            raise HTTPException(400, str(exc)) from exc
    elif source_url is not None:
        raise HTTPException(400, "source_url is only supported for YouTube sessions")
    return studio.create_session(
        title=_required_text(req.title, "title", 500),
        source_type=req.source_type,
        source_url=source_url,
        source_label=_required_text(req.source_label, "source_label", 500),
        mode=req.mode,
    )


@router.get("/sessions/{session_id}")
def get_session(session_id: int):
    result = studio.get_session(session_id)
    if result is None:
        raise HTTPException(404, "Studio session not found")
    return result


@router.patch("/sessions/{session_id}")
def update_session(session_id: int, req: UpdateSessionRequest):
    if not req.model_fields_set:
        raise HTTPException(400, "provide at least one session field to update")
    values = {}
    if "title" in req.model_fields_set:
        values["title"] = _required_text(req.title or "", "title", 500)
    if "source_label" in req.model_fields_set:
        values["source_label"] = _required_text(req.source_label or "", "source_label", 500)
    if "mode" in req.model_fields_set:
        if req.mode is None:
            raise HTTPException(400, "mode cannot be null")
        values["mode"] = req.mode
    result = studio.update_session(session_id, **values)
    if result is None:
        raise HTTPException(404, "Studio session not found")
    return result


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: int):
    if not studio.delete_session(session_id):
        raise HTTPException(404, "Studio session not found")
    from backend.studio_media import delete_original
    delete_original(session_id)
    return Response(status_code=204)


@router.post("/sessions/{session_id}/turns", status_code=201)
def add_turn(session_id: int, req: CreateTurnRequest):
    if len(req.timestamps) > 100:
        raise HTTPException(400, "a turn can contain at most 100 timestamps")
    timestamps = []
    for item in req.timestamps:
        timestamps.append({
            "seconds": _seconds(item.seconds, "timestamp") or 0,
            "label": _required_text(item.label, "timestamp label", 500),
        })
    result = studio.add_turn(
        session_id,
        role=req.role,
        content=_required_text(req.content, "content", 50_000),
        timestamps=json.dumps(timestamps),
        playback_seconds=_seconds(req.playback_seconds, "playback_seconds"),
    )
    if result is None:
        raise HTTPException(404, "Studio session not found")
    return result


@router.post("/sessions/{session_id}/notes", status_code=201)
def add_note(session_id: int, req: CreateNoteRequest):
    result = studio.add_note(
        session_id,
        seconds=_seconds(req.seconds, "seconds"),
        label=_required_text(req.label, "label", 500),
        body=_required_text(req.body, "body", 10_000),
    )
    if result is None:
        raise HTTPException(404, "Studio session not found")
    return result


@router.patch("/sessions/{session_id}/notes/{note_id}")
def update_note(session_id: int, note_id: int, req: UpdateNoteRequest):
    if not req.model_fields_set:
        raise HTTPException(400, "provide at least one note field to update")
    values = {}
    if "seconds" in req.model_fields_set:
        if req.seconds is None:
            raise HTTPException(400, "seconds cannot be null")
        values["seconds"] = _seconds(req.seconds, "seconds")
    if "label" in req.model_fields_set:
        values["label"] = _required_text(req.label or "", "label", 500)
    if "body" in req.model_fields_set:
        values["body"] = _required_text(req.body or "", "body", 10_000)
    result = studio.update_note(session_id, note_id, **values)
    if result is None:
        raise HTTPException(404, "Studio note not found")
    return result


@router.delete("/sessions/{session_id}/notes/{note_id}", status_code=204)
def delete_note(session_id: int, note_id: int):
    if not studio.delete_note(session_id, note_id):
        raise HTTPException(404, "Studio note not found")
    return Response(status_code=204)
