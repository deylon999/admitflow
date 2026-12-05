"""The favorites fixture leaves independent grouped publications intact."""
from copy import deepcopy

import pytest

from account_support import auth_app, auth_client, postgres_engine  # noqa: F401
from app.catalog.catalog_identity import competition_group_id
from app.catalog_import import import_reviewed
import reviewed_program_fixtures as fixtures


@pytest.mark.postgres
def test_favorites_fixture_selects_only_its_programs_with_grouped_catalogue(auth_client, postgres_engine, monkeypatch):
    import_reviewed(postgres_engine)
    reviews = fixtures.load_reviews()
    baseline = next(review for review in reviews if review['key'] == 'hse-design-2027')
    known_key = fixtures.FAVORITE_PROGRAMS[0]['sourceKey']
    template = next(row for row in baseline['programs'] if row['source_key'] == known_key)
    extra = deepcopy(baseline)
    extra.update(key='kan225-grouped-regression', source_namespace='kan225-grouped-regression', programs=[])
    campaign_id = fixtures.FAVORITE_PROGRAMS[0]['campaignId']
    for number in range(52):
        official_id = f'kan225-group-{number}'
        group = dict(official_id=official_id, title=f'Test competition {number}',
                     study_form='full-time', funding='budget', category='general', seats=number + 1)
        group['id'] = competition_group_id(campaign_id, extra['source_namespace'], official_id,
            study_form=group['study_form'], funding=group['funding'], category=group['category'])
        extra['programs'].append(template | dict(source_key=official_id,
            title=f'00 Test program {number:02}', study_form='full-time', groups=[group]))
    extra_ids = fixtures.publish_catalog_review_fixture(postgres_engine, extra)
    monkeypatch.setattr(fixtures, 'load_reviews', lambda: [extra, *reviews])
    fixtures.publish_reviewed_program_fixtures(postgres_engine)

    first_page = auth_client.get('/api/v1/catalog/programs?limit=50').json()
    assert first_page['total'] >= 56 and len(first_page['items']) == 50
    assert {row['id'] for row in first_page['items']}.isdisjoint(
        expected['id'] for expected in fixtures.FAVORITE_PROGRAMS)
    independent = auth_client.get('/api/v1/catalog/programs/' + extra_ids['kan225-group-0'][0]).json()
    assert independent['provenance']['kind'] == 'admissions'
    assert [group['id'] for group in independent['competitionGroups']] == [extra['programs'][0]['groups'][0]['id']]
    assert independent['competitionGroups'][0]['seats'] == 1
    compared = auth_client.get('/api/v1/catalog/compare',
                                params={'programId': [row['id'] for row in fixtures.FAVORITE_PROGRAMS]})
    assert compared.status_code == 200
    assert [row['id'] for row in compared.json()['items']] == [row['id'] for row in fixtures.FAVORITE_PROGRAMS]
    for expected in fixtures.FAVORITE_PROGRAMS:
        response = auth_client.get('/api/v1/catalog/programs/' + expected['id'])
        assert response.status_code == 200
        details = response.json()
        for key in ('id', 'programId', 'campaignId', 'universityId', 'title', 'year', 'code', 'competitionGroups'):
            assert details[key] == expected[key]
        for key, value in expected['provenance'].items():
            assert details['provenance'][key] == value
