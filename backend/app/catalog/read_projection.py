"""Transactionally maintained read keys, with an exact source-SQL fallback.

There is no TTL or background refresh. Publications and projection changes
commit together. A different organization/archive policy uses the original SQL
path until an operator synchronizes this policy in one transaction.
"""
import argparse
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select, update

from .accreditation_registry import load_registry
from .catalog_import import REVIEWED_IDS
from .national_catalog import load_catalog
from .program_catalog_models import ProgramCatalogReadFact as ReadFact, ProgramCatalogReadScope as ReadScope


@lru_cache(maxsize=1)
def _postupashkin_policy():
    path = Path(__file__).resolve().parents[1] / 'data' / 'postupashkin-catalog-policy.json'
    if not path.exists():
        return (), {}
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return (), {}
    ids = tuple(str(value) for value in payload.get('universityIds') or ())
    regions = payload.get('regions') if isinstance(payload.get('regions'), dict) else {}
    return ids, regions


def postupashkin_regions():
    return _postupashkin_policy()[1]


def _inputs():
    return load_catalog().institution_ids, load_registry().registry_only_ids, tuple(REVIEWED_IDS), _postupashkin_policy()[0]


@lru_cache(maxsize=8)
def _fingerprint(catalog_ids,registry_ids,reserved_ids,extra_ids=()):
    # Pure function keyed by the complete immutable input values. No database
    # facts, publication state, TTL or stale-result window are cached.
    known=sorted(set(list(catalog_ids)+list(registry_ids)+list(extra_ids)))
    reserved=sorted(reserved_ids)
    payload='known:\n'+'\n'.join(known)+'\nreserved:\n'+'\n'.join(reserved)
    return hashlib.sha256(payload.encode()).hexdigest()


def policy():
    catalog,registry,reserved,extra=_inputs()
    return dict(scope_hash=_fingerprint(catalog,registry,reserved,extra),
        known_ids=sorted(set(list(catalog)+list(registry)+list(extra))),reserved_ids=sorted(reserved))


def statement(db):
    if db.get_bind().dialect.name!='postgresql':
        return None
    scope_hash=db.scalar(select(ReadScope.scope_hash).where(ReadScope.id==1))
    if not matches_policy(scope_hash):
        return None
    return fact_statement()


def matches_policy(scope_hash):
    return scope_hash == _fingerprint(*_inputs())


def fact_statement():
    return select(ReadFact.public_id.label('id'),ReadFact.program_id.label('pid'),ReadFact.revision_id.label('rid'),
        ReadFact.university_id,ReadFact.year,ReadFact.sort_text,ReadFact.search_text).where(ReadFact.eligible)


def refresh_policy(engine):
    if engine.dialect.name!='postgresql':
        raise ValueError('read_projection_requires_postgresql')
    expected=policy()
    with engine.begin() as db:
        result=db.execute(update(ReadScope).where(ReadScope.id==1).values(**expected))
        if result.rowcount!=1:
            raise ValueError('read_projection_scope_missing')
    return expected['scope_hash']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['refresh-policy'])
    parser.parse_args()
    from app.core.config import Settings
    from app.core.database import make_engine
    engine=make_engine(Settings.from_env().database_url)
    try:
        print('Scope synchronized: '+refresh_policy(engine))
    finally:
        engine.dispose()


if __name__=='__main__':main()
