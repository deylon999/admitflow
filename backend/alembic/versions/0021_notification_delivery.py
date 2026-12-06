"""Add read receipts, preferences and the SMTP delivery journal."""
from alembic import op
import sqlalchemy as sa

revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def owner(*, primary_key=False):
    return sa.Column('user_id', sa.String(36), sa.ForeignKey('account_users.id', ondelete='CASCADE'),
                     primary_key=primary_key, nullable=False)


def event_id():
    return sa.Column('event_id', sa.String(36), sa.ForeignKey('notification_events.id', ondelete='CASCADE'), primary_key=True)


def moment(name, *, nullable=True):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade():
    op.create_table(
        'notification_preferences', owner(primary_key=True),
        sa.Column('in_app', sa.Boolean, nullable=False), sa.Column('event_types', sa.JSON, nullable=False),
        sa.Column('email_enabled', sa.Boolean, nullable=False), sa.Column('frequency', sa.String(12), nullable=False),
        moment('email_since'), moment('cleared_at'),
        sa.CheckConstraint("frequency IN ('off','instant','daily')", name='notification_preference_frequency'),
        sa.CheckConstraint("(email_enabled AND frequency <> 'off' AND email_since IS NOT NULL)"
                           " OR (NOT email_enabled AND email_since IS NULL)", name='notification_preference_email'),
    )
    op.create_table('notification_read_state', owner(primary_key=True), event_id(), moment('read_at', nullable=False))
    op.create_index('ix_notification_read_state_event_id', 'notification_read_state', ['event_id'])
    op.create_table(
        'notification_mail_batches', sa.Column('id', sa.String(36), primary_key=True), owner(),
        sa.Column('batch_key', sa.String(64), nullable=False), sa.Column('frequency', sa.String(12), nullable=False),
        moment('next_attempt_at', nullable=False), sa.Column('attempts', sa.Integer, nullable=False),
        sa.Column('lease_token', sa.String(36)), moment('lease_until'), moment('finished_at'),
        sa.UniqueConstraint('user_id', 'batch_key', name='uq_notification_mail_batch'),
        sa.UniqueConstraint('id', 'user_id', name='uq_notification_mail_batch_owner'),
        sa.CheckConstraint("frequency IN ('instant','daily')", name='notification_mail_frequency'),
        sa.CheckConstraint('attempts BETWEEN 0 AND 4', name='notification_mail_attempt_count'),
        sa.CheckConstraint('(lease_token IS NULL) = (lease_until IS NULL)', name='notification_mail_lease'),
    )
    op.create_index('ix_notification_mail_due', 'notification_mail_batches', ['finished_at','next_attempt_at','lease_until'])
    op.create_table(
        'notification_deliveries', event_id(), owner(primary_key=True),
        sa.Column('channel', sa.String(12), primary_key=True), sa.Column('batch_id', sa.String(36), nullable=False),
        sa.Column('status', sa.String(12), nullable=False), sa.Column('reason', sa.String(40)),
        moment('updated_at', nullable=False),
        sa.ForeignKeyConstraint(['batch_id','user_id'], ['notification_mail_batches.id','notification_mail_batches.user_id'],
                                ondelete='CASCADE', name='fk_notification_delivery_batch_owner'),
        sa.CheckConstraint("channel = 'email'", name='notification_delivery_channel'),
        sa.CheckConstraint("status IN ('pending','sent','failed','suppressed','skipped')", name='notification_delivery_status'),
    )
    op.create_index('ix_notification_deliveries_batch', 'notification_deliveries', ['batch_id','status'])
    op.create_index('ix_notification_deliveries_user_id', 'notification_deliveries', ['user_id'])
    op.create_table(
        'notification_mail_attempts', sa.Column('id', sa.String(36), primary_key=True), owner(),
        sa.Column('batch_id', sa.String(36), sa.ForeignKey('notification_mail_batches.id', ondelete='CASCADE'), nullable=False),
        moment('attempted_at', nullable=False),
    )
    op.create_index('ix_notification_attempts_when', 'notification_mail_attempts', ['attempted_at'])
    op.create_index('ix_notification_attempts_user_when', 'notification_mail_attempts', ['user_id','attempted_at'])
    op.create_index('ix_notification_attempts_batch', 'notification_mail_attempts', ['batch_id'])


def downgrade():
    for table in ('notification_mail_attempts','notification_deliveries','notification_mail_batches',
                  'notification_read_state','notification_preferences'):
        op.drop_table(table)
