"""Rebuild transcripts_fts via the shared helper.

Revision ID: 0007
Revises: 0006
Create Date: 2026-04-24

Context: migrations 0002/0005/0006 previously inlined the FTS trigger SQL and
the Phase 0 final review found that future batch_alter_table calls could
silently drop triggers. The helper (backend/fts.py) is now the single source
of truth. This migration calls it so every existing DB gets a confirmed
rebuild after upgrading, and future batch_alter_table migrations can call the
helper instead of re-implementing the trigger SQL.
"""
from alembic import op

from backend.fts import ensure_transcripts_fts


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    ensure_transcripts_fts(op.get_bind())


def downgrade() -> None:
    # No-op — downgrading just leaves the (well-formed) FTS state alone.
    pass
