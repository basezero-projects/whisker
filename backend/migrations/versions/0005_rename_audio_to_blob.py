"""rename_audio_to_blob

Revision ID: 0005
Revises: 0004
Create Date: 2026-04-24

"""
from typing import Sequence, Union

from alembic import op

from backend.fts import ensure_transcripts_fts


revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("transcripts") as batch:
        batch.alter_column("audio_path", new_column_name="blob_key")

    # Regenerate transcripts_fts after the batch_alter_table rewrite.
    ensure_transcripts_fts(op.get_bind())


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS transcripts_au")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ad")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ai")
    with op.batch_alter_table("transcripts") as batch:
        batch.alter_column("blob_key", new_column_name="audio_path")
