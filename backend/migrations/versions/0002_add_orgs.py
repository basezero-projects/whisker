"""add_orgs

Revision ID: 0002
Revises: 0001
Create Date: 2026-04-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from backend.fts import ensure_transcripts_fts


revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_DATA_TABLES = ("transcripts", "tags", "tag_rules", "claude_requests")


def upgrade() -> None:
    op.create_table(
        "orgs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("slug", sa.Text(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
    )
    # Seed the single 'local' org used by desktop and single-node self-host.
    op.execute("INSERT INTO orgs (slug) VALUES ('local')")

    local_org_id_sql = "(SELECT id FROM orgs WHERE slug='local')"

    for t in _DATA_TABLES:
        with op.batch_alter_table(t) as batch:
            batch.add_column(sa.Column("org_id", sa.Integer(), nullable=True))
        op.execute(f"UPDATE {t} SET org_id = {local_org_id_sql} WHERE org_id IS NULL")
        with op.batch_alter_table(t) as batch:
            batch.alter_column("org_id", nullable=False)
            batch.create_foreign_key(f"fk_{t}_org", "orgs", ["org_id"], ["id"])

    # Regenerate transcripts_fts after the batch_alter_table rewrite.
    ensure_transcripts_fts(op.get_bind())


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        # SQLite-only — Postgres has no FTS triggers (Phase 2 tsvector lands later).
        op.execute("DROP TRIGGER IF EXISTS transcripts_au")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ad")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ai")
    for t in _DATA_TABLES:
        with op.batch_alter_table(t) as batch:
            batch.drop_constraint(f"fk_{t}_org", type_="foreignkey")
            batch.drop_column("org_id")
    op.drop_table("orgs")
