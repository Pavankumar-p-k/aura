"""add academic memory engine tables & columns

Revision ID: 002_add_memory_engine
Revises: 001_initial
Create Date: 2026-06-19 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '002_add_memory_engine'
down_revision = '001_initial'
branch_labels = None
depends_on = None

def upgrade():
    # --- LearningEvent additions ---
    op.add_column('learning_events',
        sa.Column('subject_id', sa.UUID(), nullable=True)
    )
    op.create_foreign_key('fk_learning_events_subject_id', 'learning_events', 'subjects',
                          ['subject_id'], ['id'])

    op.add_column('learning_events',
        sa.Column('metadata', postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )

    op.add_column('learning_events',
        sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True)
    )

    # --- MasteryRecord SM-2 additions ---
    op.add_column('mastery_records',
        sa.Column('failure_count', sa.Integer(), server_default=sa.text('0'), nullable=True)
    )
    op.add_column('mastery_records',
        sa.Column('last_reviewed_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column('mastery_records',
        sa.Column('easiness_factor', sa.Float(), server_default=sa.text('2.5'), nullable=True)
    )
    op.add_column('mastery_records',
        sa.Column('interval_days', sa.Integer(), server_default=sa.text('1'), nullable=True)
    )
    op.add_column('mastery_records',
        sa.Column('next_review_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column('mastery_records',
        sa.Column('total_review_count', sa.Integer(), server_default=sa.text('0'), nullable=True)
    )

    op.create_unique_constraint('uq_student_concept_mastery', 'mastery_records',
                                ['student_id', 'concept_id'])

    # --- Confusion Patterns ---
    op.create_table('confusion_patterns',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('student_id', sa.UUID(), nullable=False),
        sa.Column('concept_id', sa.UUID(), nullable=False),
        sa.Column('consecutive_failures', sa.Integer(), server_default=sa.text('0'), nullable=True),
        sa.Column('flagged_for_review', sa.Boolean(), server_default=sa.text('false'), nullable=True),
        sa.Column('detected_reason', sa.String(), nullable=True),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['student_id'], ['students.id'], ),
        sa.ForeignKeyConstraint(['concept_id'], ['concepts.id'], ),
        sa.PrimaryKeyConstraint('id')
    )

    # --- Memory Insights ---
    op.create_table('memory_insights',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('student_id', sa.UUID(), nullable=False),
        sa.Column('concept_id', sa.UUID(), nullable=True),
        sa.Column('insight_type', sa.String(), nullable=False),
        sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('surface_text', sa.Text(), nullable=True),
        sa.Column('shown_to_student', sa.Boolean(), server_default=sa.text('false'), nullable=True),
        sa.Column('generated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(['student_id'], ['students.id'], ),
        sa.ForeignKeyConstraint(['concept_id'], ['concepts.id'], ),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('memory_insights')
    op.drop_table('confusion_patterns')
    op.drop_constraint('uq_student_concept_mastery', 'mastery_records', type_='unique')
    op.drop_column('mastery_records', 'total_review_count')
    op.drop_column('mastery_records', 'next_review_at')
    op.drop_column('mastery_records', 'interval_days')
    op.drop_column('mastery_records', 'easiness_factor')
    op.drop_column('mastery_records', 'last_reviewed_at')
    op.drop_column('mastery_records', 'failure_count')
    op.drop_column('learning_events', 'occurred_at')
    op.drop_column('learning_events', 'metadata')
    op.drop_constraint('fk_learning_events_subject_id', 'learning_events', type_='foreignkey')
    op.drop_column('learning_events', 'subject_id')
