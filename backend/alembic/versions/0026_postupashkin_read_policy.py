"""Include imported Postupashkin universities in the programme read policy."""
import hashlib
import json
from pathlib import Path

from alembic import op
import sqlalchemy as sa


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def _scope_data():
    base = Path(__file__).resolve().parents[2] / 'app' / 'data'
    initial = json.loads((Path(__file__).resolve().parents[1] / 'data' / '0015_read_scope.json').read_text(encoding='utf-8'))
    extra = json.loads((base / 'postupashkin-catalog-policy.json').read_text(encoding='utf-8'))
    return initial, extra


def _update(known_ids, reserved_ids):
    signature = 'known:\n' + '\n'.join(sorted(known_ids)) + '\nreserved:\n' + '\n'.join(sorted(reserved_ids))
    scope_hash = hashlib.sha256(signature.encode('utf-8')).hexdigest()
    # Bind serialized text so Alembic can also render PostgreSQL's offline SQL.
    scope = sa.table('program_catalog_read_scope', sa.column('id', sa.Integer), sa.column('known_ids', sa.JSON),
                     sa.column('scope_hash', sa.String), sa.column('reserved_ids', sa.JSON))
    op.execute(scope.update().where(scope.c.id == 1).values(
        known_ids=sa.cast(sa.literal(json.dumps(sorted(set(known_ids)))), sa.JSON),
        scope_hash=scope_hash,
        reserved_ids=sa.cast(sa.literal(json.dumps(sorted(set(reserved_ids)))), sa.JSON),
    ))


def upgrade():
    if op.get_bind().dialect.name != 'postgresql':
        return
    initial, extra = _scope_data()
    _update(list(initial['known_ids']) + list(extra.get('universityIds') or []), initial['reserved_ids'])


def downgrade():
    if op.get_bind().dialect.name != 'postgresql':
        return
    initial, _extra = _scope_data()
    _update(initial['known_ids'], initial['reserved_ids'])
