#!/usr/bin/env python3
"""Rehearse a quiesced synthetic PostgreSQL/raw restore; never opens a user DB."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'backend/tests'), str(ROOT)]
from scripts.ops.postgres_runtime import disposable_postgres

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text

from app.admissions import SourceSnapshot
from app.catalog.program_catalog_import import import_document
from app.catalog.program_catalog_models import ProgramCatalogRevision
from app.config import Settings
from app.core.database import make_engine
from app.operations.jobs import enqueue
from app.main import create_app
from app.operations.migrations import upgrade_schema
from app.sources.publishing import publish
from app.sources.storage import RawStore, StorageError
from source_helpers import NOW, parsed, raw, registry, seed_source
from test_api import HEADERS, VALUES, WATCH
from account_support import KEY as ACCOUNT_TEST_KEY, RecordingMailer, csrf
from test_account_login import login, verified
from test_program_catalog_import import source as reviewed_programme


def require(value, message):
    if not value:
        raise RuntimeError(message)


def inventory(engine):
    with engine.connect() as db:
        return {name: sorted(repr(tuple(row)) for row in db.execute(text(f'SELECT * FROM "{name}"')))
                for name in inspect(engine).get_table_names()}


def rehearsal_app(database_url):
    settings = Settings(database_url=database_url, auto_create_schema=False, public_origin='http://testserver',
                        auth_enabled=True, auth_rate_key=ACCOUNT_TEST_KEY)
    return create_app(settings, registration_mailer=RecordingMailer())


def save_profile(client, app, email, interval):
    verified(client, app, email=email)
    require(login(client, email=email).status_code == 200, 'Test account login failed')
    payload = {'preferences': {'notifications': True, 'notificationRefresh': interval}}
    result = client.put('/api/v1/account/profile', json=payload, headers=csrf(client))
    require(result.status_code == 200 and result.json()['preferences']['notificationRefresh'] == interval,
            'Notification preference setup failed')
    return result.json()


def rehearse(runtime, folder, *, archive_sgu=False):
    source_url, restored_url = runtime.url(), runtime.url('admitflow_test_restored')
    source = make_engine(source_url)
    restored = make_engine(restored_url)
    try:
        upgrade_schema(source)
        if archive_sgu:
            from test_sgu_adapter import BINDING,KEY,response as sgu_response
            from app.sources.pilots import register_sgu
            os.environ['SOURCE_IDENTITY_KEY']=KEY.hex()  # Synthetic fixture key; never printed.
        store = RawStore(folder / 'source-raw')
        app = rehearsal_app(source_url)
        with TestClient(app) as owner, TestClient(app) as other:
            require(owner.post('/api/v1/session', headers=HEADERS).status_code == 204, 'Owner bootstrap failed')
            require(other.post('/api/v1/session', headers=HEADERS).status_code == 204, 'Other bootstrap failed')
            create_headers = HEADERS | {'Idempotency-Key': 'restore-create-001'}
            created = owner.post('/api/v1/watches', json=WATCH, headers=create_headers)
            require(created.status_code == 201, 'Create failed')
            watch = created.json()
            path = f"/api/v1/watches/{watch['id']}"
            update_headers = HEADERS | {'Idempotency-Key': 'restore-update-001'}
            updated = owner.post(path + '/snapshots', json=VALUES | {'rank': 121}, headers=update_headers)
            require(updated.status_code == 201, 'Update failed')
            removed = owner.post('/api/v1/watches', json=WATCH, headers=HEADERS | {'Idempotency-Key': 'restore-deleted-001'})
            require(removed.status_code == 201, 'Tombstone preparation failed')
            require(owner.delete('/api/v1/watches/' + removed.json()['id'], headers=HEADERS).status_code == 204, 'Delete failed')
            detail = owner.get(path).json()
            deadline = owner.get('/api/v1/session').json()
            owner_profile = save_profile(owner, app, 'restore-owner@example.org', 'minute')
            other_profile = save_profile(other, app, 'restore-other@example.org', 'five_minutes')
            owner_cookies, other_cookies = dict(owner.cookies), dict(other.cookies)
        if archive_sgu:
            register_sgu(source,enable=True,registry=app.state.source_registry)
            response=sgu_response();adapter=app.state.source_registry.resolve(BINDING)
            publish(source,BINDING.source_id,adapter.parse(response,BINDING),response,store,registry=app.state.source_registry)
            with TestClient(app) as owner:
                owner.cookies.update(owner_cookies)
                def confirm(code):
                    found=owner.post(f'/api/v1/sources/{BINDING.source_id}/lookup',json={'publicCode':code},headers=HEADERS)
                    require(found.status_code==200,'Fixture lookup failed')
                    return {'confirmationToken':found.json()['confirmationToken']}
                from app.competitions.scenario_storage import enable_scenarios
                enable_scenarios(source,BINDING.source_id,registry=app.state.source_registry)
                archive_body=confirm('FIXTURE-000020')
                archive_saved=owner.post('/api/v1/subscriptions',json=archive_body,headers=HEADERS)
                require(archive_saved.status_code==201,'Archive save failed')
                archive_path=f"/api/v1/subscriptions/{archive_saved.json()['id']}"
                retired_body=confirm('FIXTURE-000002')
                retired=owner.post('/api/v1/subscriptions',json=retired_body,headers=HEADERS)
                require(retired.status_code==201,'Archive tombstone setup failed')
                require(owner.delete('/api/v1/subscriptions/'+retired.json()['id'],headers=HEADERS).status_code==204,'Archive delete failed')
                from test_scenario_storage import changed_consent
                changed,response=changed_consent(app,folder)
                publish(source,BINDING.source_id,changed,response,store,registry=app.state.source_registry)
                archive_scenarios=owner.get(archive_path+'/scenario-history').json()
                require(archive_scenarios['total']==2,'Scenario history setup differs')
                changes=owner.get('/api/v1/changes').json()
                require(changes['total']==1 and changes['unreadCount']==1,'Change event setup differs')
                event_id=changes['items'][0]['id']
                require(owner.post('/api/v1/changes/'+event_id+'/seen',headers=HEADERS).status_code==200,'Seen setup failed')
                seen_changes=owner.get('/api/v1/changes').json()
                archive_history=owner.get(archive_path+'/history').json()
                require(archive_history['total']==2,'Archive history setup differs')
                archive_facts=owner.get('/api/v1/subscriptions').json()
        else:
            seed_source(source)
            for response in (raw(), raw(b'second synthetic raw payload', NOW + timedelta(minutes=1))):
                publish(source, 'source-1', parsed(), response, store, registry=registry(), allow_unattested=True)
            enqueue(source, 'source-1', now=NOW)
        programme_body, programme_review = reviewed_programme('hse')
        result = import_document(source, programme_review, programme_body, store)
        require(result['outcome'] == 'published', 'Programme catalogue setup failed')
        programme_query = {'universityId': programme_review['university_id'], 'year': programme_review['year']}
        with TestClient(app) as visitor:
            response = visitor.get('/api/v1/catalog/programs', params=programme_query)
            require(response.status_code == 200 and response.json()['total'] == result['programs'],
                    'Published programme is missing from the catalog')
            programme_page = response.json()
        orphan_hash = store.put(b'orphan excluded from the referenced backup')
        before = inventory(source)
        backup_start = time.monotonic()
        # All writers are quiesced. Keep raw publication/retention excluded throughout dump+copy.
        with store.locked():
            dump = runtime.command('pg_dump', '-U', 'admitflow', '-d', 'admitflow_test_native', '-Fc',
                                   check=True, capture_output=True).stdout
            with source.connect() as db:
                hashes = sorted(set(db.scalars(select(SourceSnapshot.payload_hash))) |
                                set(db.scalars(select(ProgramCatalogRevision.original_sha256))))
            require(programme_review['original_sha256'] in hashes and orphan_hash not in hashes,
                    'Backup raw scope differs')
            saved_raw = {digest: store.read(digest) for digest in hashes}
        backup_seconds = time.monotonic() - backup_start
        (folder / 'database.dump').write_bytes(dump)
        runtime.command('createdb', '-U', 'admitflow', 'admitflow_test_corrupt', check=True, capture_output=True)
        bad = runtime.command('pg_restore', '-U', 'admitflow', '-d', 'admitflow_test_corrupt',
                              '--single-transaction', '--exit-on-error', '--no-owner', input=dump[:len(dump)//2], capture_output=True)
        require(bad.returncode != 0, 'Truncated archive was accepted')
        corrupt = make_engine(runtime.url('admitflow_test_corrupt'))
        try:
            require(inspect(corrupt).get_table_names() == [], 'Failed restore left partial tables')
        finally:
            corrupt.dispose()
        restore_start = time.monotonic()
        runtime.command('createdb', '-U', 'admitflow', 'admitflow_test_restored', check=True, capture_output=True)
        runtime.command('pg_restore', '-U', 'admitflow', '-d', 'admitflow_test_restored',
                        '--single-transaction', '--exit-on-error', '--no-owner', input=dump, check=True, capture_output=True)
        restored_store = RawStore(folder / 'restored-raw')
        for digest, body in saved_raw.items():
            restored_store.put(body, digest)
        require(inventory(restored) == before, 'Restored table contents differ')
        restored_app = rehearsal_app(restored_url)
        with TestClient(restored_app) as owner, TestClient(restored_app) as other:
            owner.cookies.update(owner_cookies)
            other.cookies.update(other_cookies)
            require(owner.get(path).json() == detail, 'Manual history differs')
            require(owner.get('/api/v1/session').json() == deadline, 'Owner deadline/scope differs')
            require(other.get(path).status_code == 404, 'Ownership isolation failed')
            require(other.get('/api/v1/watches').json() == [], 'Foreign owner sees data')
            require(owner.get('/api/v1/account/profile').json() == owner_profile, 'Owner preferences differ')
            require(other.get('/api/v1/account/profile').json() == other_profile, 'Foreign account preferences differ')
            retry = owner.post('/api/v1/watches', json=WATCH, headers=create_headers)
            require(retry.status_code == 201 and retry.json() == watch, 'Create replay differs')
            retry = owner.post(path + '/snapshots', json=VALUES | {'rank': 121}, headers=update_headers)
            require(retry.status_code == 201 and retry.json() == updated.json(), 'Update replay differs')
            require(owner.post('/api/v1/watches', json=WATCH, headers=HEADERS | {'Idempotency-Key': 'restore-deleted-001'}).status_code == 410, 'Tombstone resurrected data')
            require(owner.get(path).json() == detail, 'Retries changed history')
            if archive_sgu:
                require(owner.get('/api/v1/subscriptions').json()==archive_facts,'Restored archive facts differ')
                require(owner.get(archive_path+'/history').json()==archive_history,'Restored archive history differs')
                require(owner.get(archive_path+'/scenario-history').json()==archive_scenarios,'Restored scenario versions differ')
                require(owner.get('/api/v1/changes').json()==seen_changes,'Restored change/seen state differs')
                require(other.get('/api/v1/changes').json()['total']==0,'Restored events leaked')
                require(other.get(archive_path+'/history').status_code==404,'Restored archive ownership failed')
                require(other.get('/api/v1/subscriptions').json()==[],'Restored archive owner leaked')
                retry=owner.post('/api/v1/subscriptions',json=archive_body,headers=HEADERS)
                require(retry.status_code==201 and retry.json()==archive_saved.json(),'Restored archive confirmation replay differs')
                require(owner.post('/api/v1/subscriptions',json=retired_body,headers=HEADERS).status_code==410,'Restored archive tombstone resurrected')
                found=owner.post(f'/api/v1/sources/{BINDING.source_id}/lookup',json={'publicCode':'FIXTURE-000001'},headers=HEADERS)
                require(found.status_code==200 and found.json()['found'],'Restored identity key/source lookup differs')
        with TestClient(restored_app) as visitor:
            require(visitor.get('/api/v1/account/profile').status_code == 401, 'Anonymous profile access succeeded')
            response = visitor.get('/api/v1/catalog/programs', params=programme_query)
            require(response.status_code == 200 and response.json() == programme_page, 'Restored public catalog differs')
        for digest, body in saved_raw.items():
            require(restored_store.read(digest) == body, 'Raw bytes differ')
        restore_seconds = time.monotonic() - restore_start
        digest = hashes[0]
        (restored_store.root / digest).write_bytes(b'corrupt raw')
        try:
            restored_store.read(digest)
        except StorageError as error:
            require(error.code == 'raw_hash_mismatch', 'Unexpected corruption refusal')
        else:
            raise RuntimeError('Corrupt raw was accepted')
        return dict(success=True, tables=len(before), counts={name: len(rows) for name, rows in before.items()},
                    referencedRawFiles=len(hashes), dumpBytes=len(dump), dumpSha256=hashlib.sha256(dump).hexdigest(),
                    backupSeconds=round(backup_seconds, 3), restoreAndValidationSeconds=round(restore_seconds, 3),
                    corruptionChecks=['truncated archive rolls back all tables', 'raw SHA256 mismatch refused'],
                    ownership=True, exactHistory=True, exactTableContents=True, retryAndTombstone=True,
                    accountPreferences=True, programmeOriginals=True,
                    archiveFacts=archive_sgu,archiveHistory=archive_sgu,identityKeyContinuity=archive_sgu,scenarioVersions=archive_sgu,changeSeenState=archive_sgu,
                    rpo='0 writes during quiesced rehearsal only; production RPO not measured')
    finally:
        source.dispose()
        restored.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--archive-sgu',action='store_true',help='Use anonymized real SGU DOM, never fetch external websites')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='admitflow-restore-') as folder:
        with disposable_postgres() as runtime:
            report = rehearse(runtime, Path(folder),archive_sgu=args.archive_sgu)
    report.update(recordedAt=datetime.now(timezone.utc).isoformat(), cleanup=True,
                  scope=('anonymized SGU573-row archive+synthetic consent change/scenarios/events/seen' if args.archive_sgu else 'synthetic')+';disposable PostgreSQL17/quiesced rehearsal,no production backup guarantee')
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
