"""Synthetic evidence and publications for native discovery tests only."""
from copy import deepcopy
import json

from app.catalog.catalog_identity import competition_group_id
from app.catalog.exam_requirements import DEFAULT_PATH, parse
from app.catalog.program_catalog_import import _scope
from app.catalog.program_catalog_review import load_reviews
from reviewed_program_fixtures import publish_catalog_review_fixture
from sqlalchemy.orm import Session


def seed_group_discovery(engine, destination):
    review = deepcopy(next(row for row in load_reviews() if row['key'] == 'hse-design-2027'))
    review.update(key='kan224-group-fixture', source_namespace='kan224-group-fixture', programs=[],
                  url='https://example.org/programmes', final_url='https://example.org/programmes',
                  original_sha256='e1' * 32)
    with Session(engine) as db, db.begin():
        _, campaign, _, _ = _scope(db, review)
        campaign_id = campaign.id
    source = {'id': 'test-entrance-rules', 'universityId': review['university_id'], 'title': 'Synthetic entrance rules',
              'url': 'https://example.org/entrance-rules', 'documentDate': '2027-01-01', 'sha256': 'e2' * 32,
              'pages': [1], 'checkedAt': '2027-01-02T00:00:00Z', 'crossCheck': None}
    artifact = json.loads(DEFAULT_PATH.read_bytes())
    artifact['sources'].append(source)
    result = {}
    cases = {
        'alpha': [('Low minima', 'full-time', 'budget', 'general', 21, [('math', 40), ('informatics', 40)], []),
                  ('High minima', 'full-time', 'budget', 'target-quota', 10, [('math', 90), ('informatics', 90)], [])],
        'split': [('Mathematics only', 'full-time', 'budget', 'general', 12, [('math', 50)], []),
                  ('Informatics only', 'part-time', 'paid', 'general', None, [('informatics', 50)], [])],
        'unknown': [('Known high minimum', 'full-time', 'paid', 'general', None, [('math', 90)], []),
                    ('Unverified contest', 'full-time', 'paid', 'general', None, None, None)],
        'partial': [('Unverified additional tests', 'full-time', 'budget', 'general', None, [('math', 50)], None)],
        'no-rules': [('Rules unavailable', 'full-time', 'budget', 'general', None, None, None)],
        'mismatched': [('Mismatched evidence', 'full-time', 'budget', 'general', None, [('chemistry', 50)], [])],
    }
    for key, candidates in cases.items():
        groups = []
        for number, (title, form, funding, category, seats, options, additional) in enumerate(candidates):
            official_id = f'{key}-{number}'
            identifier = competition_group_id(campaign_id, review['source_namespace'], official_id,
                                               study_form=form, funding=funding, category=category)
            group = dict(id=identifier, official_id=official_id, title=title, study_form=form,
                         funding=funding, category=category, seats=seats)
            groups.append(group)
            if options is not None:
                artifact['groups'].append(dict(
                    groupId=identifier, year=2027, level='bachelor',
                    code='09.03.02' if key == 'mismatched' else '09.03.01',
                    studyForm=form, source=source['id'], benefits=None, notes=[],
                    tests=[dict(position=i, options=[dict(subject=subject, minScore=score)])
                           for i, (subject, score) in enumerate(options, 1)],
                    additionalTests=additional,
                ))
        review['programs'].append(dict(source_key=key, title=f'Group Discovery {key}', code='09.03.01',
                                       study_form=None, funding=None, category=None, seats=None,
                                       admission_totals=None, groups=groups))
        result[key] = {'groups': [g['id'] for g in groups]}
    published = publish_catalog_review_fixture(engine, review)
    for key, (public_id, _, _) in published.items():
        result[key]['id'] = public_id
    body = json.dumps(artifact, ensure_ascii=False).encode()
    parse(body)
    destination.write_bytes(body)
    return result
