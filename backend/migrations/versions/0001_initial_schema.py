"""initial_schema

Revision ID: 0001
Revises:
Create Date: 2026-04-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"

    op.create_table(
        "transcripts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("phase", sa.Text()),
        sa.Column("text", sa.Text()),
        sa.Column("segments", sa.Text()),
        sa.Column("duration", sa.Float()),
        sa.Column("structure", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.Column("audio_path", sa.Text()),
        sa.Column("progress", sa.Float()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sqlite_autoincrement=True,
    )
    op.create_index("idx_transcripts_created", "transcripts", [sa.text("created_at DESC")])

    op.create_table(
        "claude_requests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("transcript_id", sa.Integer(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_creation_input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_read_input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sqlite_autoincrement=True,
    )
    op.create_index("idx_claude_requests_created", "claude_requests", [sa.text("created_at DESC")])
    op.create_index("idx_claude_requests_transcript", "claude_requests", ["transcript_id"])

    op.create_table(
        "tags",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        # COLLATE NOCASE matches legacy init_schema() on SQLite so
        # case-insensitive tag lookups (`WHERE name = ? COLLATE NOCASE`) still
        # hit the UNIQUE index. Postgres has no NOCASE collation; case-insensitive
        # uniqueness is enforced via LOWER(name) in application code (see
        # db.create_tag) and the index below.
        sa.Column(
            "name",
            sa.Text(collation="NOCASE") if is_sqlite else sa.Text(),
            nullable=False,
            unique=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sqlite_autoincrement=True,
    )

    op.create_table(
        "transcript_tags",
        sa.Column("transcript_id", sa.Integer(), sa.ForeignKey("transcripts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", sa.Integer(), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("idx_transcript_tags_tag", "transcript_tags", ["tag_id"])

    op.create_table(
        "tag_rules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tag_id", sa.Integer(), sa.ForeignKey("tags.id", ondelete="CASCADE"), nullable=False),
        sa.Column("keyword", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
        sqlite_autoincrement=True,
    )
    op.create_index("idx_tag_rules_tag", "tag_rules", ["tag_id"])

    if is_sqlite:
        # FTS5 virtual table + triggers — mirrors init_schema() behaviour exactly.
        # SQLite-only: Postgres uses tsvector-based search (lands in Phase 2,
        # currently stubbed in backend/search/pg_fts.py).
        op.execute("""
            CREATE VIRTUAL TABLE transcripts_fts USING fts5(
                title, text,
                content='transcripts',
                content_rowid='id',
                tokenize='unicode61 remove_diacritics 2'
            )
        """)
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
    else:
        # Postgres: enforce case-insensitive tag uniqueness via a functional
        # unique index on LOWER(name). The plain UNIQUE on `name` above is
        # case-sensitive on Postgres; this index makes "Foo" and "foo" collide
        # the same way SQLite's NOCASE collation does.
        op.create_index(
            "uq_tags_name_lower",
            "tags",
            [sa.text("LOWER(name)")],
            unique=True,
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.execute("DROP TRIGGER IF EXISTS transcripts_au")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ad")
        op.execute("DROP TRIGGER IF EXISTS transcripts_ai")
        op.execute("DROP TABLE IF EXISTS transcripts_fts")
    else:
        op.drop_index("uq_tags_name_lower", table_name="tags")
    op.drop_index("idx_tag_rules_tag", table_name="tag_rules")
    op.drop_table("tag_rules")
    op.drop_index("idx_transcript_tags_tag", table_name="transcript_tags")
    op.drop_table("transcript_tags")
    op.drop_table("tags")
    op.drop_index("idx_claude_requests_transcript", table_name="claude_requests")
    op.drop_index("idx_claude_requests_created", table_name="claude_requests")
    op.drop_table("claude_requests")
    op.drop_index("idx_transcripts_created", table_name="transcripts")
    op.drop_table("transcripts")
