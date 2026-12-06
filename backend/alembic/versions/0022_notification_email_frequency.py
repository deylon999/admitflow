"""Normalize disabled notification email settings and enforce the invariant."""
from alembic import op

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None

NAME = 'notification_preference_disabled_frequency'


def upgrade():
    op.execute("UPDATE notification_preferences SET frequency = 'off' WHERE NOT email_enabled AND frequency <> 'off'")
    with op.batch_alter_table('notification_preferences') as table:
        table.create_check_constraint(NAME, "email_enabled OR frequency = 'off'")


def downgrade():
    with op.batch_alter_table('notification_preferences') as table:
        table.drop_constraint(NAME, type_='check')
