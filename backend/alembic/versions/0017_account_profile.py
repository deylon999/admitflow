"""Owner-bound account profile, EGE scores, preferences and consents."""
from alembic import op
import sqlalchemy as sa

from app.auth.account_profile_models import EXAM_SUBJECT_SQL

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'account_profiles',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('display_name', sa.String(80), nullable=True),
        sa.Column('city', sa.String(120), nullable=True),
        sa.Column('target_year', sa.Integer, nullable=True),
        sa.Column('theme', sa.String(16), nullable=False, server_default='system'),
        sa.Column('notify_changes', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('personal_data_consent', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('notifications_consent', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("display_name IS NULL OR length(display_name) BETWEEN 1 AND 80",
                           name='account_profile_display_name'),
        sa.CheckConstraint("city IS NULL OR length(city) BETWEEN 1 AND 120", name='account_profile_city'),
        sa.CheckConstraint('target_year IS NULL OR target_year BETWEEN 2020 AND 2100',
                           name='account_profile_target_year'),
        sa.CheckConstraint("theme IN ('system', 'light', 'dark')", name='account_profile_theme'),
    )
    op.create_table(
        'account_exam_scores',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('subject', sa.String(24), primary_key=True),
        sa.Column('score', sa.Integer, nullable=False),
        sa.CheckConstraint('score >= 0 AND score <= 100', name='account_exam_score_range'),
        sa.CheckConstraint(f'subject IN ({EXAM_SUBJECT_SQL})', name='account_exam_subject'),
    )


def downgrade():
    op.drop_table('account_exam_scores')
    op.drop_table('account_profiles')
