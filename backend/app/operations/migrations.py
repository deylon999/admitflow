from app.auth import accounts  # Register account tables for non-HTTP migration callers.
from app.auth import account_profile_models  # Register owner-bound profile tables.
from app.catalog import program_catalog_models  # Register programme evidence without HTTP imports.
from pathlib import Path
from functools import lru_cache

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


@lru_cache(maxsize=1)
def schema_heads():
    config = Config(str(Path(__file__).resolve().parents[2]/'alembic.ini'))
    return frozenset(ScriptDirectory.from_config(config).get_heads())


def ensure_restore_complete(engine):
    if engine.dialect.name=='sqlite' and engine.url.database not in (None,'',':memory:'):
        marker=Path(engine.url.database).resolve().parent/'restore.pending'
        if marker.exists() or marker.is_symlink():
            raise RuntimeError('Database restore is incomplete; inspect it and restore into a new directory.')


def upgrade_schema(engine):
    ensure_restore_complete(engine)
    config = Config(str(Path(__file__).resolve().parents[2]/'alembic.ini'))
    with engine.connect() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config,'head')
