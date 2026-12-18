"""Add the account's in-app notification refresh preference."""

from alembic import op
import sqlalchemy as sa


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('account_profiles', sa.Column(
        'notification_refresh', sa.String(16), nullable=False, server_default='manual',
    ))


def downgrade():
    op.drop_column('account_profiles', 'notification_refresh')
