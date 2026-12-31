"""Persist teacher conversations and evidence.

Revision ID: 5e217d51b7a0
Revises: 9372522535e6
"""

from alembic import op
import sqlalchemy as sa


revision = "5e217d51b7a0"
down_revision = "9372522535e6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("teacher_id", sa.String(36), sa.ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id", ondelete="SET NULL")),
        sa.Column("submission_id", sa.String(36), sa.ForeignKey("submissions.id", ondelete="SET NULL")),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("job", sa.JSON()),
        sa.Column("raw_result", sa.JSON()),
        sa.Column("previews", sa.JSON()),
        sa.Column("reviews", sa.JSON(), nullable=False),
        sa.Column("rubrics", sa.JSON(), nullable=False),
        sa.Column("assessment", sa.JSON()),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
    )
    op.create_index("ix_conversations_teacher_id", "conversations", ["teacher_id"])
    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("data", sa.JSON()),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index("ix_conversation_messages_conversation_id", "conversation_messages", ["conversation_id"])
    op.create_table(
        "conversation_files",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("file_name", sa.String(), nullable=False),
        sa.Column("media_type", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index("ix_conversation_files_conversation_id", "conversation_files", ["conversation_id"])


def downgrade():
    op.drop_table("conversation_files")
    op.drop_table("conversation_messages")
    op.drop_table("conversations")
