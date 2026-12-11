"""Alembic migrations — run forward on a fresh DB, verify expected schema."""
import subprocess
from pathlib import Path

from sqlalchemy import create_engine, inspect


def _alembic(args: list[str], cwd: Path):
    # Resolve to absolute path — Windows subprocess doesn't search cwd for
    # the executable, so a relative python.exe path triggers WinError 2.
    py = (cwd / "backend" / ".venv" / "Scripts" / "python.exe").resolve()
    r = subprocess.run(
        [str(py), "-m", "alembic"] + args,
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise AssertionError(f"alembic failed:\nSTDOUT:{r.stdout}\nSTDERR:{r.stderr}")
    return r


def test_initial_migration_creates_schema(tmp_path, monkeypatch):
    db_file = tmp_path / "mig.db"
    url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)

    whisker_root = Path(__file__).resolve().parents[2]
    _alembic(["-c", "backend/alembic.ini", "upgrade", "head"], cwd=whisker_root)

    eng = create_engine(url)
    insp = inspect(eng)
    tables = set(insp.get_table_names())
    # 0001 produces exactly the tables that existed pre-Phase-0.
    assert {"transcripts", "claude_requests", "tags", "transcript_tags", "tag_rules"} <= tables
    assert "alembic_version" in tables

    cols = {c["name"] for c in insp.get_columns("transcripts")}
    # After 0005 audio_path is renamed to blob_key; 0006 adds source_path.
    assert cols == {
        "id", "org_id", "url", "title", "status", "phase", "text", "segments",
        "duration", "structure", "error", "blob_key", "source_path", "progress",
        "created_at", "updated_at",
    }
