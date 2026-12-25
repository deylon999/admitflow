"""Allow outlier published score values from captured Postupashkin rows."""
from alembic import op
import sqlalchemy as sa


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('candidate_entries') as batch:
        batch.alter_column('score', existing_type=sa.Numeric(8, 2), type_=sa.Numeric(12, 2), existing_nullable=True)


def downgrade():
    with op.batch_alter_table('candidate_entries') as batch:
        batch.alter_column('score', existing_type=sa.Numeric(12, 2), type_=sa.Numeric(8, 2), existing_nullable=True)
