"""add knowledge_conflicts and conflict_resolutions tables

Revision ID: 005_add_conflict_resolution
Revises: 004_add_pagerank
Create Date: 2026-07-11 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

# revision identifiers, used by Alembic.
revision = '005_add_conflict_resolution'
down_revision = '004_add_pagerank'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        'knowledge_conflicts',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('concept_id', UUID(as_uuid=True), sa.ForeignKey('concepts.id'), nullable=False),
        sa.Column('claim_a_id', UUID(as_uuid=True), sa.ForeignKey('evidence_records.id'), nullable=False),
        sa.Column('claim_b_id', UUID(as_uuid=True), sa.ForeignKey('evidence_records.id'), nullable=False),
        sa.Column('conflict_type', sa.String(), nullable=False),
        sa.Column('severity', sa.String(), server_default=sa.text("'medium'")),
        sa.Column('resolution_status', sa.String(), server_default=sa.text("'open'")),
        sa.Column('shared_terms', JSONB(), server_default=sa.text("'[]'::jsonb")),
        sa.Column('analysis', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
    )

    op.create_table(
        'conflict_resolutions',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('conflict_id', UUID(as_uuid=True), sa.ForeignKey('knowledge_conflicts.id'), nullable=False),
        sa.Column('resolution_type', sa.String(), nullable=False),
        sa.Column('explanation', sa.Text()),
        sa.Column('confidence', sa.Float(), server_default=sa.text('0.5')),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('NOW()')),
    )

def downgrade():
    op.drop_table('conflict_resolutions')
    op.drop_table('knowledge_conflicts')
