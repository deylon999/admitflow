"""Migrated, isolated PostgreSQL fixture shared by native runtime suites."""
import os

import pytest
from sqlalchemy import MetaData, Table

from app.migrations import upgrade_schema
from pg_support import isolated_postgres


def reflect_tables(connection, names):
    """Capture the columns of the revision under test before comparing its rows after an upgrade."""
    metadata = MetaData()
    return tuple(Table(name, metadata, autoload_with=connection, resolve_fks=False) for name in names)


@pytest.fixture
def postgres_engine():
    if not os.getenv('TEST_DATABASE_URL'):
        pytest.skip('Requires a disposable PostgreSQL test database')
    with isolated_postgres(os.environ['TEST_DATABASE_URL']) as engine:
        upgrade_schema(engine)
        yield engine
