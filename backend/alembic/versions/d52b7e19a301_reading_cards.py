"""Persist reading cards separately from metadata and generated drafts."""
from alembic import op
import sqlalchemy as sa

revision = "d52b7e19a301"
down_revision = "800720e48ecf"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reading_card",
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("paper.id"), primary_key=True),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("ai_drafts", sa.JSON(), nullable=False),
        sa.Column("ai_evidence", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("review_date", sa.String(10)),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("reading_card")
