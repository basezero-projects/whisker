"""add_source_path

Revision ID: 0006
Revises: 0005
Create Date: 2026-04-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from backend.fts import ensure_transcripts_fts


revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"

    if is_sqlite:
        # Drop FTS triggers up-front. batch_alter_table on SQLite only drops
        # triggers when it rewrites the table (rename / drop column / column type
        # change); for add_column it takes a fast path that leaves triggers in
        # place. Whether the fast path kicks in depends on SQLAlchemy version, so
        # drop + re-create unconditionally to stay deterministic.
        # Postgres has no FTS triggers (FTS lands in Phase 2 via tsvector).
        op.execute("DROP TRIGGER IF EXISTS transcripts_au")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ad")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ai")

    with op.batch_alter_table("transcripts") as batch:
        batch.add_column(sa.Column("source_path", sa.Text()))

    # Backfill: any existing row where blob_key is an absolute filesystem path
    # (dropped-file case) gets its blob_key moved to source_path, and blob_key
    # cleared. Absolute path detection: starts with a drive letter (Windows)
    # or a forward slash (POSIX).
    op.execute("""
        UPDATE transcripts
           SET source_path = blob_key,
               blob_key    = NULL
         WHERE blob_key IS NOT NULL
           AND (
                 substr(blob_key, 2, 2) = ':\\'
              OR substr(blob_key, 2, 2) = ':/'
              OR substr(blob_key, 1, 1) = '/'
           )
    """)

    # Regenerate transcripts_fts after the batch_alter_table rewrite.
    ensure_transcripts_fts(op.get_bind())


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.execute("DROP TRIGGER IF EXISTS transcripts_au")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ad")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ai")
    # Move source_path values back into blob_key so nothing is orphaned.
    op.execute("UPDATE transcripts SET blob_key = source_path WHERE source_path IS NOT NULL AND blob_key IS NULL")
    with op.batch_alter_table("transcripts") as batch:
        batch.drop_column("source_path")
    if is_sqlite:
        # Recreate triggers after downgrade (batch dropped them on SQLite).
        op.execute("""
            CREATE TRIGGER transcripts_ai AFTER INSERT ON transcripts BEGIN
                INSERT INTO transcripts_fts(rowid, title, text)
                VALUES (new.id, COALESCE(new.title, ''), COALESCE(new.text, ''));
            END
        """)
        op.execute("""
            CREATE TRIGGER transcripts_ad AFTER DELETE ON transcripts BEGIN
                INSERT INTO transcripts_fts(transcripts_fts, rowid, title, text)
                VALUES('delete', old.id, COALESCE(old.title, ''), COALESCE(old.text, ''));
            END
        """)
        op.execute("""
            CREATE TRIGGER transcripts_au AFTER UPDATE ON transcripts BEGIN
                INSERT INTO transcripts_fts(transcripts_fts, rowid, title, text)
                VALUES('delete', old.id, COALESCE(old.title, ''), COALESCE(old.text, ''));
                INSERT INTO transcripts_fts(rowid, title, text)
                VALUES (new.id, COALESCE(new.title, ''), COALESCE(new.text, ''));
            END
        """)
