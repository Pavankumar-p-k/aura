"""add semantic concept layer columns & candidate_concepts table

Revision ID: 003_semantic_concept_layer
Revises: 002_add_memory_engine
Create Date: 2026-06-22 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '003_semantic_concept_layer'
down_revision = '002_add_memory_engine'
branch_labels = None
depends_on = None

def upgrade():
    # --- Concept additions ---
    op.add_column('concepts',
        sa.Column('chunk_count', sa.Integer(), server_default=sa.text('0'), nullable=True)
    )
    op.add_column('concepts',
        sa.Column('last_centroid_update', sa.DateTime(timezone=True), nullable=True)
    )

    # --- Candidate Concepts queue ---
    op.create_table('candidate_concepts',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('subject_id', sa.UUID(), nullable=False),
        sa.Column('suggested_name', sa.String(), nullable=True),
        sa.Column('chunk_text_sample', sa.Text(), nullable=False),
        sa.Column('chunk_id', sa.UUID(), nullable=False),
        sa.Column('nearest_concept_id', sa.UUID(), nullable=True),
        sa.Column('similarity_score', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column('reviewed', sa.Boolean(), server_default=sa.text('false'), nullable=True),
        sa.ForeignKeyConstraint(['subject_id'], ['subjects.id'], ),
        sa.ForeignKeyConstraint(['nearest_concept_id'], ['concepts.id'], ),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('candidate_concepts')
    op.drop_column('concepts', 'last_centroid_update')
    op.drop_column('concepts', 'chunk_count')
