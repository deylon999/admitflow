"""Add an append-only event journal and explicit account subscriptions."""
from alembic import op
import sqlalchemy as sa

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'notification_events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('dedupe_key', sa.String(64), nullable=False, unique=True),
        sa.Column('event_type', sa.String(24), nullable=False),
        sa.Column('object_type', sa.String(24), nullable=False),
        sa.Column('object_id', sa.String(80), nullable=False),
        sa.Column('snapshot_id', sa.String(36), sa.ForeignKey('source_snapshots.id', ondelete='CASCADE')),
        sa.Column('revision_id', sa.String(36), sa.ForeignKey('program_catalog_revisions.id', ondelete='CASCADE')),
        sa.Column('guest_subscription_id', sa.String(36), sa.ForeignKey('subscriptions.id', ondelete='CASCADE')),
        sa.Column('source', sa.String(36), nullable=False),
        sa.Column('before', sa.JSON, nullable=False),
        sa.Column('after', sa.JSON, nullable=False),
        sa.Column('provenance', sa.JSON, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("object_type IN ('program','competition_group')", name='notification_event_object'),
        sa.CheckConstraint(
            "(guest_subscription_id IS NULL AND event_type IN ('snapshot_added','seats_changed','source_error'))"
            " OR (guest_subscription_id IS NOT NULL AND event_type IN ('rank_changed','score_changed','consent_changed')"
            " AND object_type = 'competition_group')", name='notification_event_audience',
        ),
    )
    op.create_index('ix_notification_events_object_time', 'notification_events', ['object_type', 'object_id', 'created_at', 'id'])
    op.create_index('ix_notification_events_time', 'notification_events', ['created_at', 'id'])
    op.create_index('ix_notification_events_snapshot', 'notification_events', ['snapshot_id', 'event_type'])
    op.create_index('ix_notification_events_guest_subscription_id', 'notification_events', ['guest_subscription_id'])
    op.create_table(
        'notification_subscriptions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('account_users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('object_type', sa.String(24), nullable=False),
        sa.Column('object_id', sa.String(80), nullable=False),
        sa.Column('event_types', sa.JSON, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('eligible_since', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("object_type IN ('program','competition_group')", name='notification_subscription_object'),
        sa.UniqueConstraint('user_id', 'object_type', 'object_id', name='uq_notification_subscription'),
    )
    op.create_index('ix_notification_subscriptions_object', 'notification_subscriptions', ['object_type', 'object_id', 'user_id'])


def downgrade():
    op.drop_table('notification_subscriptions')
    op.drop_table('notification_events')
