"""hnsw index on paper_chunk.embedding

Revision ID: b31c5f7d9e10
Revises: a8aacb802a49
Create Date: 2026-11-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b31c5f7d9e10"
down_revision: Union[str, None] = "a8aacb802a49"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_chunk_embedding_hnsw",
        "paper_chunk",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_chunk_embedding_hnsw", table_name="paper_chunk")
