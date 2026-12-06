"""Append events in the same transaction that verifies and publishes facts."""
import hashlib
import json
from urllib.parse import urlsplit, urlunsplit
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import and_, inspect, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import aliased

from app.admissions import Assessment, CandidateEntry, PublishedSnapshot, SourceSnapshot, Subscription
from app.catalog.program_catalog_models import ProgramCatalogFact
from app.core.time import utc
from .models import NotificationEvent

SOURCE_ERRORS = frozenset({
    'timeout', 'tls_error', 'network_error', 'dns_unavailable', 'http_error', 'rate_limited',
    'access_denied', 'invalid_format', 'invalid_schema', 'incomplete_list', 'row_count_mismatch',
    'row_count_drop', 'capacity_mismatch', 'source_time_regressed',
})


def safe_url(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
        return None
    return urlunsplit((parts.scheme, parts.netloc, parts.path, '', ''))


def append_event(db, *, event_type, object_type, object_id, source, before, after, provenance, now,
                 snapshot_id=None, revision_id=None, guest_subscription_id=None, revision_key=None):
    key = hashlib.sha256(json.dumps([
        event_type, object_type, object_id, source, snapshot_id, revision_id, guest_subscription_id, revision_key,
    ], separators=(',', ':')).encode()).hexdigest()
    insert = sqlite_insert if db.get_bind().dialect.name == 'sqlite' else pg_insert
    db.execute(insert(NotificationEvent).values(
        id=str(uuid5(NAMESPACE_URL, 'admitflow/notification/' + key)), dedupe_key=key,
        event_type=event_type, object_type=object_type, object_id=object_id, source=source,
        snapshot_id=snapshot_id, revision_id=revision_id, guest_subscription_id=guest_subscription_id,
        before=before, after=after, provenance=provenance, created_at=now,
    ).on_conflict_do_nothing(index_elements=['dedupe_key']))


def snapshot_context(snapshot, source, scope):
    return {'kind': snapshot.kind, 'url': safe_url(snapshot.fetched_url or source.url),
            'checkedAt': utc(snapshot.fetched_at).isoformat(), 'sha256': snapshot.payload_hash, 'scope': scope}


def guest_changes(db, previous, current, emit):
    old, new = aliased(CandidateEntry), aliased(CandidateEntry)
    confirmed = select(Assessment.subscription_id).join(SourceSnapshot, SourceSnapshot.id == Assessment.snapshot_id).where(
        Assessment.rules_version == 'source-confirmation-v1', SourceSnapshot.source_id == current.source_id,
    )
    rows = db.execute(select(
        Subscription.id, old.official_rank, new.official_rank, old.score, new.score, old.consent, new.consent,
    ).select_from(Subscription).join(old, and_(old.snapshot_id == previous.id, old.candidate_key == Subscription.candidate_key))
      .join(new, and_(new.snapshot_id == current.id, new.candidate_key == Subscription.candidate_key))
      .where(Subscription.group_id == current.group_id, Subscription.id.in_(confirmed),
             (old.official_rank != new.official_rank) | (old.score != new.score) | (old.consent != new.consent))
      .with_for_update(of=Subscription)).all()
    for guest_id, old_rank, rank, old_score, score, old_consent, consent in rows:
        for event, field, before, after in (
            ('rank_changed', 'rank', old_rank, rank),
            ('score_changed', 'score', old_score, score),
            ('consent_changed', 'consent', old_consent, consent),
        ):
            if before is not None and after is not None and before != after:
                if field == 'score':
                    before, after = str(before), str(after)
                emit(event, {field: before}, {field: after}, guest_subscription_id=guest_id)


def publish_snapshot(db, source, group, campaign, previous, current, *, now):
    if (previous and previous.id == current.id) or not current.complete or not current.normalized_hash:
        return
    scope = [campaign.id, campaign.year, campaign.level, group.official_id,
             group.study_form, group.funding, group.category, current.adapter_version]
    provenance = snapshot_context(current, source, scope)
    def emit(event, before, after, **options):
        append_event(db, event_type=event, object_type='competition_group', object_id=group.id,
                     source=source.id, snapshot_id=current.id, before=before, after=after,
                     provenance=provenance, now=now, **options)

    baseline = db.scalar(select(NotificationEvent).join(SourceSnapshot).where(
        NotificationEvent.event_type == 'snapshot_added', SourceSnapshot.source_id == source.id,
        SourceSnapshot.kind == previous.kind, SourceSnapshot.normalized_hash == previous.normalized_hash,
        SourceSnapshot.fetched_at <= previous.fetched_at,
    ).order_by(SourceSnapshot.fetched_at.desc(), NotificationEvent.id).limit(1)) if previous else None
    comparable = (baseline and previous.complete and previous.kind == current.kind
                  and baseline.provenance['scope'] == scope)
    if comparable and previous.normalized_hash == current.normalized_hash:
        return
    emit('snapshot_added', {'rowCount': previous.row_count} if comparable else {},
         {'rowCount': current.row_count})
    if comparable:
        if previous.seats is not None and current.seats is not None and previous.seats != current.seats:
            emit('seats_changed', {'seats': previous.seats}, {'seats': current.seats})
        guest_changes(db, previous, current, emit)


def source_failed(db, source, snapshot, code, *, check_id, now):
    if (not source.enabled or snapshot is None or not snapshot.complete
            or not snapshot.normalized_hash or code not in SOURCE_ERRORS or code == source.last_error_code):
        return
    append_event(db, event_type='source_error', object_type='competition_group', object_id=source.group_id,
                 source=source.id, snapshot_id=snapshot.id, before={}, after={'errorCode': code},
                 provenance={'kind': snapshot.kind, 'url': safe_url(source.url), 'checkedAt': utc(now).isoformat()},
                 revision_key=check_id, now=now)


def publish_programs(db, document, revision, previous, *, now):
    # The importer also prepares populated databases at historical revisions.
    # Start recording events only after the journal migration is installed.
    if revision.verification_status != 'verified' or not inspect(db.connection()).has_table(
        NotificationEvent.__tablename__
    ):
        return
    old = aliased(ProgramCatalogFact)
    current = ProgramCatalogFact
    pairs = db.execute(select(current, old).outerjoin(old, and_(
        old.revision_id == (previous.id if previous else ''), old.program_id == current.program_id,
    )).where(current.revision_id == revision.id)).all()
    for fact, prior in pairs:
        provenance = {'kind': 'admissions', 'url': safe_url(revision.original_url),
                      'checkedAt': utc(revision.checked_at).isoformat(), 'sha256': revision.original_sha256}
        def emit(event, before, after):
            append_event(db, event_type=event, object_type='program', object_id=fact.public_id,
                         source=document.id, revision_id=revision.id, before=before, after=after,
                         provenance=provenance, now=now)
        # Parser/review replays of the same official publication do not announce a new document.
        if prior is None or previous.original_sha256 != revision.original_sha256:
            emit('snapshot_added', {}, {'title': fact.title})
        if (prior and fact.code is not None and fact.study_form is not None
                and (prior.campaign_id, prior.code, prior.study_form, prior.funding, prior.category)
                == (fact.campaign_id, fact.code, fact.study_form, fact.funding, fact.category)):
            for key, before, after in (
                ('seats', prior.seats, fact.seats),
                ('budgetSeats', (prior.admission_totals or {}).get('budget_total'),
                 (fact.admission_totals or {}).get('budget_total')),
            ):
                if before is not None and after is not None and before != after:
                    emit('seats_changed', {key: before}, {key: after})
                    break
