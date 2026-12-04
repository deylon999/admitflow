"""Replay the normalized facts of the shipped reviews in a disposable browser schema."""
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.catalog.program_catalog_import import _program, _scope, scoped_id
from app.catalog.program_catalog_models import (
    ProgramCatalogFact, ProgramCatalogPublication, ProgramCatalogRevision,
)
from app.catalog.program_catalog_review import canonical_hash, load_reviews


def publish_reviewed_program_fixtures(engine):
    # This fixture starts at the reviewed-facts boundary. The import suite
    # separately exercises raw hashes, extractors and publication validation.
    with Session(engine) as db, db.begin():
        for review in load_reviews():
            assert review['verification_status'] == 'verified'
            records = review['programs']
            assert all(not record['groups'] for record in records)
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
                completeness=review['completeness'], program_count=len(records), group_count=0,
                university_name=university.name,
            )
            db.add(revision)
            db.flush()
            for record in records:
                program = _program(db, campaign, review, record)
                facts = {key: value for key, value in record.items() if key != 'groups'}
                db.add(ProgramCatalogFact(
                    revision_id=revision.id, program_id=program.id, campaign_id=campaign.id,
                    public_id=scoped_id('program-scope', program.id, campaign.id), **facts,
                    evidence={'originalSha256': review['original_sha256'], 'fixture': 'reviewed-facts-replay'},
                    search_text=f"{record['title']} {record['code'] or ''} {university.name}".casefold(),
                    sort_text=record['title'].casefold(),
                ))
            db.flush()
            db.add(ProgramCatalogPublication(document_id=document.id, revision_id=revision.id))
            db.flush()
