"""Replay selected reviewed facts in an isolated test schema."""
from datetime import date, datetime
import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.admissions import CompetitionGroup, CompetitionGroupProgram
from app.catalog.program_catalog_import import _program, _scope, scoped_id
from app.catalog.program_catalog_models import (
    ProgramCatalogFact, ProgramCatalogGroupFact, ProgramCatalogPublication, ProgramCatalogRevision,
)
from app.catalog.program_catalog_review import canonical_hash, load_reviews


FAVORITE_PROGRAMS = json.loads(
    (Path(__file__).resolve().parents[2] / 'shared/favorites-reviewed.json').read_text(encoding='utf-8')
)
GROUP_FIELDS = ('official_id', 'title', 'study_form', 'funding', 'category', 'seats')


def _publish_review(db, review, records):
    # Replay normalized facts and their links. The importer tests verify raw hashes and extraction.
    assert review['verification_status'] == 'verified'
    university, campaign, document, _ = _scope(db, review)
    review_hash = canonical_hash(review)
    revision = ProgramCatalogRevision(
        id=scoped_id('program-revision', document.id, review['original_sha256'],
                     review['extractor_version'], review_hash),
        document_id=document.id, campaign_id=campaign.id, original_url=review['url'],
        final_url=review['final_url'], content_type=review['content_type'],
        document_type=review['document_type'], verification_status=review['verification_status'],
        fetched_at=datetime.fromisoformat(review['fetched_at']),
        checked_at=datetime.fromisoformat(review['checked_at']),
        publication_date=date.fromisoformat(review['publication_date']) if review['publication_date'] else None,
        original_sha256=review['original_sha256'], extractor_version=review['extractor_version'],
        review_sha256=review_hash, normalized_sha256=canonical_hash(records),
        completeness=review['completeness'], program_count=len(records),
        group_count=len({group['id'] for record in records for group in record['groups']}),
        university_name=university.name,
    )
    db.add(revision)
    db.flush()
    identities = {}
    for record in records:
        program = _program(db, campaign, review, record)
        public_id = scoped_id('program-scope', program.id, campaign.id)
        identities[record['source_key']] = (public_id, program.id, campaign.id)
        facts = {key: record[key] for key in
                 ('source_key', 'title', 'code', 'study_form', 'funding', 'category', 'seats', 'admission_totals')}
        db.add(ProgramCatalogFact(
            revision_id=revision.id, program_id=program.id, campaign_id=campaign.id,
            public_id=public_id, **facts,
            evidence={'originalSha256': review['original_sha256'], 'fixture': 'reviewed-facts-replay'},
            search_text=f"{record['title']} {record['code'] or ''} {university.name}".casefold(),
            sort_text=record['title'].casefold(),
        ))
        db.flush()
        for value in record['groups']:
            group_id = value['id']
            fields = {key: value[key] for key in GROUP_FIELDS}
            group = db.get(CompetitionGroup, group_id)
            if group is None:
                db.add(CompetitionGroup(id=group_id, campaign_id=campaign.id, **fields))
                db.flush()
            else:
                assert group.campaign_id == campaign.id
                assert {key: getattr(group, key) for key in fields} == fields
            if db.get(CompetitionGroupProgram, (group_id, program.id)) is None:
                db.add(CompetitionGroupProgram(group_id=group_id, program_id=program.id, campaign_id=campaign.id))
                db.flush()
            db.add(ProgramCatalogGroupFact(
                revision_id=revision.id, program_id=program.id, campaign_id=campaign.id,
                group_id=group_id, facts=value,
            ))
    db.flush()
    db.add(ProgramCatalogPublication(document_id=document.id, revision_id=revision.id))
    db.flush()
    return identities


def publish_catalog_review_fixture(engine, review):
    """Add an independent reviewed document to the test catalogue."""
    with Session(engine) as db, db.begin():
        return _publish_review(db, review, review['programs'])


def publish_reviewed_program_fixtures(engine):
    selected = {}
    for expected in FAVORITE_PROGRAMS:
        selected.setdefault(expected['reviewKey'], []).append(expected)
    reviews = {review['key']: review for review in load_reviews() if review['key'] in selected}
    assert reviews.keys() == selected.keys()
    with Session(engine) as db, db.begin():
        for key, expected_records in selected.items():
            review = reviews[key]
            by_key = {record['source_key']: record for record in review['programs']}
            records = [by_key[expected['sourceKey']] for expected in expected_records]
            identities = _publish_review(db, review, records)
            for record, expected in zip(records, expected_records, strict=True):
                assert identities[expected['sourceKey']] == (expected['id'], expected['programId'], expected['campaignId'])
                assert (review['university_id'], review['year']) == (expected['universityId'], expected['year'])
                assert (record['title'], record['code'], record['study_form'], record['funding'], record['seats']) == (
                    expected['title'], expected['code'], expected['studyForm'], expected['funding'], expected['seats'],
                )
                assert record['groups'] == expected['competitionGroups']
                source = expected['provenance']
                assert (review['url'], review['original_sha256'], datetime.fromisoformat(review['checked_at'])) == (
                    source['url'], source['originalSha256'], datetime.fromisoformat(source['verifiedAt']),
                )
