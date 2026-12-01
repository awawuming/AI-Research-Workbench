"""Persistent analysis history and versioned cross-paper annotations."""
from alembic import op
import sqlalchemy as sa

revision = 'e73c19a24601'
down_revision = 'd52b7e19a301'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('analysis_run',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('primary_paper_id', sa.Integer(), sa.ForeignKey('paper.id'), nullable=False),
        sa.Column('paper_ids', sa.JSON(), nullable=False),
        sa.Column('mode', sa.String(24), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('cache_key', sa.String(64), nullable=False),
        sa.Column('provider', sa.String(100), nullable=False),
        sa.Column('model', sa.String(200), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('sources', sa.JSON(), nullable=False),
        sa.Column('error', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True)))
    op.create_index('ix_analysis_run_primary_paper_id', 'analysis_run', ['primary_paper_id'])
    op.create_index('ix_analysis_run_cache_key', 'analysis_run', ['cache_key'])
    op.create_table('research_annotation',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_paper_id', sa.Integer(), sa.ForeignKey('paper.id'), nullable=False),
        sa.Column('source_paper_id', sa.Integer(), sa.ForeignKey('paper.id'), nullable=False),
        sa.Column('paper_file_id', sa.Integer(), sa.ForeignKey('paper_file.id'), nullable=False),
        sa.Column('page', sa.Integer(), nullable=False),
        sa.Column('quote', sa.Text(), nullable=False),
        sa.Column('rects', sa.JSON(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True)))
    op.create_index('ix_research_annotation_owner_paper_id', 'research_annotation', ['owner_paper_id'])


def downgrade():
    op.drop_table('research_annotation')
    op.drop_table('analysis_run')
