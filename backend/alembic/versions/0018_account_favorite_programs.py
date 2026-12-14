"""Add an owner-scoped list of favorite catalog programs."""
import sqlalchemy as sa
from alembic import op

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'account_favorite_programs',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('account_users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('program_id', sa.String(36), sa.ForeignKey('programs.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('public_id', sa.String(36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_account_favorite_programs_program_id', 'account_favorite_programs', ['program_id'])


def downgrade():
    op.drop_table('account_favorite_programs')
