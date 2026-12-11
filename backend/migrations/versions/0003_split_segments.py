"""split_segments

Revision ID: 0003
Revises: 0002
Create Date: 2026-04-24

"""
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "segments",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "transcript_id",
            sa.Integer(),
            sa.ForeignKey("transcripts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.Text()),
        sa.Column("text", sa.Text(), nullable=False),
    )
    op.create_index("idx_segments_transcript", "segments", ["transcript_id"])

    # Backfill from existing JSON blobs.
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, segments FROM transcripts WHERE segments IS NOT NULL")
    ).fetchall()
    for row in rows:
        try:
            segs = json.loads(row.segments) or []
        except (ValueError, TypeError):
            continue
        for seg in segs:
            start = seg.get("start")
            end = seg.get("end")
            txt = seg.get("text")
            if start is None or end is None or txt is None:
                continue
            bind.execute(
                sa.text(
                    "INSERT INTO segments (transcript_id, start_ms, end_ms, text) "
                    "VALUES (:t, :s, :e, :x)"
                ),
                {
                    "t": row.id,
                    "s": int(round(start * 1000)),
                    "e": int(round(end * 1000)),
                    "x": txt,
                },
            )


def downgrade() -> None:
    op.drop_index("idx_segments_transcript", table_name="segments")
    op.drop_table("segments")
