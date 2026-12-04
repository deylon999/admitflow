"""KAN-218 PR6: confirmed groups are ready for KAN-227 list attachment."""
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.admissions import CompetitionGroup
from app.catalog_import import import_reviewed
from app.catalog.kan227_handoff import handoff_report


def test_confirmed_groups_expose_a_stable_handoff_contract(client, application):
    import_reviewed(application.state.engine)
    with Session(application.state.engine) as db:
        report = handoff_report(db)
    assert report['contract'] == 'kan-227' and report['ready'] is True
    assert report['counts']['competitionGroups'] == 2
    assert report['counts']['groupsWithoutPrograms'] == 2
    assert {check['status'] for check in report['checks']} == {'pass'}
    assert {group['id'] for group in report['samples']['groups']} == {'sgu-2026-4588', 'sgu-2026-4576'}
    sample = next(group for group in report['samples']['groups'] if group['id'] == 'sgu-2026-4588')
    assert set(sample) == {'id', 'officialId', 'campaignId', 'universityId', 'year', 'level', 'title',
                           'studyForm', 'funding', 'category', 'seats', 'programIds', 'sourceIds'}
    assert (sample['officialId'], sample['year'], sample['level']) == ('4588', 2026, 'bachelor')
    assert sample['studyForm'] and sample['funding'] and sample['category'] and sample['seats'] == 16
    assert sample['programIds'] == [] and sample['sourceIds'] == []


def test_handoff_refuses_a_group_without_confirmed_discriminators(client, application):
    import_reviewed(application.state.engine)
    with Session(application.state.engine) as db:
        db.execute(update(CompetitionGroup).values(funding=''))
        db.commit()
        report = handoff_report(db)
    assert report['ready'] is False
    failed = {check['id'] for check in report['checks'] if check['status'] == 'fail'}
    assert failed == {'group_discriminators_confirmed'}
