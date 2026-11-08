"""identifiers unique only for live papers (soft-delete aware)

Revision ID: c47d1a92e3b8
Revises: b31c5f7d9e10
Create Date: 2026-11-07

软删除的论文不应占用 DOI/arXiv 唯一约束（回收站论文允许与在库论文同标识符，
恢复时由合并流程处理冲突）。把全列唯一约束换成 deleted_at IS NULL 的部分唯一索引。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c47d1a92e3b8"
down_revision: Union[str, None] = "b31c5f7d9e10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("paper_doi_key", "paper", type_="unique")
    op.drop_constraint("paper_arxiv_id_key", "paper", type_="unique")
    op.create_index(
        "uq_paper_doi_live", "paper", ["doi"], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_paper_arxiv_id_live", "paper", ["arxiv_id"], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_paper_arxiv_id_live", table_name="paper")
    op.drop_index("uq_paper_doi_live", table_name="paper")
    op.create_unique_constraint("paper_doi_key", "paper", ["doi"])
    op.create_unique_constraint("paper_arxiv_id_key", "paper", ["arxiv_id"])
