"""add page_rank column to concepts

Revision ID: 004_add_pagerank
Revises: 003_semantic_concept_layer
Create Date: 2026-06-22 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '004_add_pagerank'
down_revision = '003_semantic_concept_layer'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('concepts',
        sa.Column('page_rank', sa.Float(), server_default=sa.text('0.0'), nullable=True)
    )

def downgrade():
    op.drop_column('concepts', 'page_rank')
