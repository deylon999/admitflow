from app.accreditation_registry import load_registry
from dataclasses import replace
from datetime import timedelta

from sqlalchemy import event, insert
from sqlalchemy.orm import Session

from app.admissions import CompetitionGroup, PublishedSnapshot, Source, SourceSnapshot
from app.coverage import coverage
from app.national_coverage import national_coverage
from app.operations.source_job_models import SourceJob
from app.sources.publishing import publish
from app.sources.registry import Registry
from app.sources.status import source_status
from app.sources.storage import RawStore
from source_helpers import BINDING, NOW, parsed, raw, registry, seed_source, synthetic_attestation


def test_public_catalog_does_not_imply_automatic_coverage(client):
    response=client.get('/api/v1/coverage')
    assert response.status_code==200 and 'set-cookie' not in response.headers
    data=response.json()
    assert data['catalogUniversities']==1257
    assert data['registryTotal']==1257 and data['registryEdition']==2025
    assert data['automaticSources']==data['publishedGroups']==data['freshGroups']==0
    assert data['nationalTotal']==load_registry().denominator


def test_only_attested_enabled_groups_with_rules_count_as_automatic(source_engine,tmp_path):
    seed_source(source_engine)
    attested=Registry((replace(registry()._adapters['synthetic-v1'],attested=True,attestation=synthetic_attestation()),))
    published=publish(source_engine,'source-1',parsed(),raw(),RawStore(tmp_path/'raw'),registry=attested)
    with Session(source_engine) as db:
        assert coverage(db,registry=attested,now=NOW)['automaticSources']==0
        group=db.get(CompetitionGroup,'group-1')
        group.coverage='automatic'
        group.rules_version='synthetic-rules'
        db.commit()
        result=coverage(db,registry=attested,now=NOW)
        assert result['automaticSources']==result['publishedGroups']==result['archiveGroups']==1
        assert result['freshGroups']==0
        db.get(SourceSnapshot,published).complete=False
        db.commit()
        assert coverage(db,registry=attested,now=NOW)['publishedGroups']==0
        db.get(Source,'source-1').enabled=False
        db.commit()
        assert coverage(db,registry=attested,now=NOW)['automaticSources']==0
        assert coverage(db,now=NOW)['automaticSources']==0


def test_reviewed_imports_are_counted_from_published_scopes_without_fabricating_automation(source_engine,tmp_path):
    from app.sources.pilots import register_sgu
    from app.sources.profile_registration import register_profile
    from app.sources.table_profiles import GUAP
    from app.sources.registry import runtime_registry
    from app.scenario_storage import enable_scenarios
    from test_sgu_adapter import BINDING,KEY,response
    from test_table_family import fetch,binding
    import os
    from unittest.mock import patch
    with patch.dict(os.environ,{'SOURCE_IDENTITY_KEY':KEY.hex()}):reviewed=runtime_registry()
    register_sgu(source_engine,enable=True,registry=reviewed);register_profile(source_engine,GUAP,enable=True,registry=reviewed)
    with Session(source_engine) as db:
        before=coverage(db,registry=reviewed,now=NOW);assert before['registeredSources']==before['reviewedSources']==2 and before['importedSources']==0 and before['lastImportedAt'] is None
    for profile,raw_value,scope in ((None,response(),BINDING),(GUAP,fetch(GUAP),binding(GUAP))):
        publish(source_engine,scope.source_id,reviewed.resolve(scope).parse(raw_value,scope),raw_value,RawStore(tmp_path/'raw'),registry=reviewed)
        enable_scenarios(source_engine,scope.source_id,registry=reviewed)
    with Session(source_engine) as db:
        result=coverage(db,registry=reviewed,now=NOW)
        assert result['importedSources']==result['importedGroups']==result['importedUniversities']==result['archiveImportedGroups']==2
        assert result['importedRows']==1154 and result['conditionalGroups']==1
        assert result['automaticSources']==result['publishedGroups']==result['freshGroups']==0 and result['nationalTotal']==load_registry().denominator
        assert result['lastImportedAt']==max(response().fetched_at,fetch(GUAP).fetched_at)
        # Duplicate legacy/common proofs do not add scopes;held lastgood remains an archive.
        db.get(Source,BINDING.source_id).last_error_code='operator_quarantine';db.commit()
        assert coverage(db,registry=reviewed,now=NOW)==result
        db.get(Source,GUAP.source_id).enabled=False;db.commit()
        disabled=coverage(db,registry=reviewed,now=NOW);assert disabled['registeredSources']==2 and disabled['reviewedSources']==disabled['importedGroups']==1
        db.get(SourceSnapshot,db.get(PublishedSnapshot,BINDING.source_id).snapshot_id).complete=False;db.commit()
        assert coverage(db,registry=reviewed,now=NOW)['importedGroups']==0


def snapshot_metadata(source_id, group_id, version, *, kind='archive', fetched_at=NOW):
    return dict(
        id=f'snapshot-{source_id}', source_id=source_id, group_id=group_id, kind=kind,
        adapter_version=version, complete=True, normalized_hash='a' * 64, payload_hash='b' * 64,
        fetched_at=fetched_at, row_count=7, seats=10,
    )


def test_freshness_and_archive_classification_match_source_status(source_engine):
    seed_source(source_engine, snapshot_kind='live', last_success_at=NOW)
    adapter = replace(
        registry().resolve(BINDING, allow_unattested=True),
        attested=True, attestation=replace(synthetic_attestation(), kind='live'),
    )
    reviewed = Registry((adapter,))
    with Session(source_engine) as db:
        group = db.get(CompetitionGroup, BINDING.group_id)
        group.coverage = 'automatic'
        group.rules_version = 'listed-consent-v1'
        db.add(Source(
            id='archive', group_id=group.id, enabled=True, snapshot_kind='archive',
            url=BINDING.url, domain=BINDING.domain, adapter_version='legacy-v1',
        ))
        db.flush()
        db.add_all([
            SourceSnapshot(**snapshot_metadata(BINDING.source_id, group.id, adapter.version, kind='live')),
            SourceSnapshot(**snapshot_metadata('archive', group.id, 'legacy-v1', fetched_at=NOW + timedelta(seconds=1))),
        ])
        db.flush()
        db.add(PublishedSnapshot(source_id=BINDING.source_id, snapshot_id='snapshot-source-1'))
        db.commit()
        assert source_status(db, BINDING.source_id, registry=reviewed, now=NOW)['state'] == 'fresh'
        assert coverage(db, registry=reviewed, now=NOW)['freshGroups'] == 1

        db.add(SourceJob(source_id=BINDING.source_id, state='running', token='lease',
                         lease_until=NOW, next_run_at=NOW))
        db.commit()
        status = source_status(db, BINDING.source_id, registry=reviewed, now=NOW)
        assert (status['state'], status['workerState']) == ('source_error', 'expired')
        assert coverage(db, registry=reviewed, now=NOW)['freshGroups'] == 0

        db.delete(db.get(SourceJob, BINDING.source_id))
        db.add(PublishedSnapshot(source_id='archive', snapshot_id='snapshot-archive'))
        db.commit()
        archive = source_status(db, 'archive', registry=reviewed, now=NOW)
        assert (archive['state'], archive['dataKind'], archive['adapterAvailable']) == ('archived', 'archive', False)
        result = coverage(db, registry=reviewed, now=NOW)
        assert result['registeredSources'] == result['importedSources'] == 2
        assert result['reviewedSources'] == result['automaticSources'] == 1
        assert result['importedGroups'] == result['importedUniversities'] == result['publishedGroups'] == 1
        assert result['freshGroups'] == result['archiveGroups'] == result['archiveImportedGroups'] == 0
        assert result['conditionalGroups'] == 1 and result['importedRows'] == 14
        assert result['lastImportedAt'] == NOW + timedelta(seconds=1)

        source = db.get(Source, BINDING.source_id)
        source.url += '?unreviewed'
        db.commit()
        assert source_status(db, BINDING.source_id, registry=reviewed, now=NOW)['state'] == 'unsupported'
        result = coverage(db, registry=reviewed, now=NOW)
        assert result['reviewedSources'] == result['automaticSources'] == 0
        assert result['publishedGroups'] == 1 and result['importedSources'] == 2


def test_coverage_reports_use_constant_queries_without_candidate_entries(source_engine):
    seed_source(source_engine, adapter_version='legacy-v1')
    source_ids = [BINDING.source_id, *(f'legacy-{index}' for index in range(1, 5960))]
    group_ids = [BINDING.group_id, *(f'group-{source_id}' for source_id in source_ids[1:])]
    with Session(source_engine) as db:
        db.execute(insert(CompetitionGroup), [
            dict(id=group_id, campaign_id='campaign-1', official_id=group_id, title='Archived group',
                 study_form='full-time', funding='budget', category='general', coverage='manual')
            for group_id in group_ids[1:]
        ])
        db.execute(insert(Source), [
            dict(id=source_id, group_id=group_id, url=BINDING.url, domain=BINDING.domain,
                 adapter_version='legacy-v1', enabled=True)
            for source_id, group_id in zip(source_ids[1:], group_ids[1:], strict=True)
        ])
        db.execute(insert(SourceSnapshot), [
            snapshot_metadata(source_id, group_id, 'legacy-v1')
            for source_id, group_id in zip(source_ids, group_ids, strict=True)
        ])
        db.execute(insert(PublishedSnapshot), [
            dict(source_id=source_id, snapshot_id=f'snapshot-{source_id}') for source_id in source_ids
        ])
        db.commit()

    statements = []

    def record_statement(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(source_engine, 'before_cursor_execute', record_statement)
    try:
        with Session(source_engine) as db:
            result = coverage(db, now=NOW)
            coverage_statements = statements.copy()
            statements.clear()
            national = national_coverage(db, now=NOW)
    finally:
        event.remove(source_engine, 'before_cursor_execute', record_statement)

    assert len(coverage_statements) == 3
    assert len(statements) <= 25
    assert all('candidate_entries' not in statement.lower() for statement in coverage_statements + statements)
    assert result['registeredSources'] == result['importedSources'] == 5960
    assert result['importedGroups'] == result['archiveImportedGroups'] == 5960
    assert result['importedUniversities'] == 1 and result['importedRows'] == 5960 * 7
    assert result['reviewedSources'] == result['automaticSources'] == result['publishedGroups'] == 0
    assert national['lists']['groups'] == national['lists']['archiveGroups'] == 5960
    assert national['sources']['byState'] == national['operations']['sources']['byState'] == {'archived': 5960}
