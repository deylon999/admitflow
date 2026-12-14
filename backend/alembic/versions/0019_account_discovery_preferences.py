"""Add saved discovery filters without modifying profiles or favorite programs."""
from alembic import op
import sqlalchemy as sa

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'account_discovery_preferences',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('account_profiles.user_id', ondelete='CASCADE'), primary_key=True),
        sa.Column('filters', sa.JSON(none_as_null=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table('account_discovery_preferences')
