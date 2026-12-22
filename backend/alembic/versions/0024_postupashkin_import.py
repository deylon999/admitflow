"""Extend campaign/program levels and keep source group metrics for Postupashkin import."""
from alembic import op
import sqlalchemy as sa


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None

LEVELS = "'bachelor', 'specialist', 'master', 'aspirantura', 'basic_higher', 'specialized_higher', 'unknown'"


def upgrade():
    with op.batch_alter_table('campaigns') as batch:
        batch.drop_constraint('campaign_level', type_='check')
        batch.create_check_constraint('campaign_level', f'level IN ({LEVELS})')
    with op.batch_alter_table('programs') as batch:
        batch.drop_constraint('program_level', type_='check')
        batch.create_check_constraint('program_level', f'level IN ({LEVELS})')
    with op.batch_alter_table('competition_groups') as batch:
        batch.add_column(sa.Column('stats', sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table('competition_groups') as batch:
        batch.drop_column('stats')
    with op.batch_alter_table('programs') as batch:
        batch.drop_constraint('program_level', type_='check')
        batch.create_check_constraint('program_level', "level IN ('bachelor', 'specialist')")
    with op.batch_alter_table('campaigns') as batch:
        batch.drop_constraint('campaign_level', type_='check')
        batch.create_check_constraint('campaign_level', "level IN ('bachelor', 'specialist', 'master')")
