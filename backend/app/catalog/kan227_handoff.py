"""Read-only handoff contract for attaching KAN-227 competition lists.

KAN-227 binds official applicant lists to already confirmed competition
groups. This report never creates or re-keys identities: it only proves that
stored groups carry a stable ID, campaign scope, confirmed discriminators and
source bindings that list adapters can use as-is.
"""
import argparse
from datetime import datetime, timezone
import json

from sqlalchemy import and_, exists, func, inspect, select
from sqlalchemy.orm import Session

from app.admissions import (
    Campaign, CampaignProgram, CompetitionGroup, CompetitionGroupProgram, Program,
    PublishedSnapshot, Source, SourceSnapshot,
)
from app.catalog.program_catalog_models import (
    ProgramCatalogFact as Fact, ProgramCatalogGroupFact as GroupFact,
    ProgramCatalogPublication as Publication,
)


def _check(identifier, failures, detail):
    return dict(id=identifier, status='fail' if failures else 'pass', failures=failures, detail=detail)


def _count(db, statement):
    return int(db.scalar(statement) or 0)


def _duplicates(db, columns):
    grouped = select(*columns, func.count()).group_by(*columns).having(func.count() > 1).subquery()
    return _count(db, select(func.count()).select_from(grouped))


def handoff_report(db, *, now=None, sample_size=10):
    now = now or datetime.now(timezone.utc)
    schema = inspect(db.connection())
    has_facts = schema.has_table(Publication.__tablename__)

    checks = [
        _check('campaign_identity_unique',
               _duplicates(db, (Campaign.university_id, Campaign.year, Campaign.level)),
               'Кампания однозначна по вузу, году и уровню.'),
        _check('group_identity_unique',
               _duplicates(db, (CompetitionGroup.campaign_id, CompetitionGroup.official_id)),
               'Официальный ID конкурса уникален внутри кампании.'),
        _check('group_discriminators_confirmed', _count(db, select(func.count()).select_from(CompetitionGroup).where(
                   (CompetitionGroup.study_form == '') | (CompetitionGroup.funding == '')
                   | (CompetitionGroup.category == '') | (CompetitionGroup.seats < 0))),
               'Форма, финансирование и категория подтверждены; места null или неотрицательны.'),
        _check('group_campaign_present', _count(db, select(func.count()).select_from(CompetitionGroup).outerjoin(
                   Campaign, Campaign.id == CompetitionGroup.campaign_id).where(Campaign.id.is_(None))),
               'Каждый конкурс принадлежит существующей кампании.'),
        _check('link_campaign_scope', _count(db, select(func.count()).select_from(CompetitionGroupProgram)
                   .join(CompetitionGroup, CompetitionGroup.id == CompetitionGroupProgram.group_id)
                   .outerjoin(CampaignProgram, and_(CampaignProgram.program_id == CompetitionGroupProgram.program_id,
                       CampaignProgram.campaign_id == CompetitionGroupProgram.campaign_id))
                   .where((CompetitionGroupProgram.campaign_id != CompetitionGroup.campaign_id)
                          | CampaignProgram.program_id.is_(None))),
               'Связь программа-конкурс существует в одной кампании с обеих сторон.'),
        _check('source_group_binding', _count(db, select(func.count()).select_from(Source).outerjoin(
                   CompetitionGroup, CompetitionGroup.id == Source.group_id).where(CompetitionGroup.id.is_(None))),
               'Источник конкурсного списка привязан к существующему конкурсу.'),
        _check('snapshot_source_binding', _count(db, select(func.count()).select_from(SourceSnapshot)
                   .join(Source, Source.id == SourceSnapshot.source_id)
                   .where(SourceSnapshot.group_id != Source.group_id))
                   + _count(db, select(func.count()).select_from(PublishedSnapshot)
                   .join(SourceSnapshot, SourceSnapshot.id == PublishedSnapshot.snapshot_id)
                   .join(Source, Source.id == SourceSnapshot.source_id)
                   .where((PublishedSnapshot.source_id != Source.id) | (SourceSnapshot.group_id != Source.group_id))),
               'Снимки и их публикации не меняют конкурс источника.'),
        _check('program_identity_present', _count(db, select(func.count()).select_from(Program).where(
                   (func.length(func.trim(Program.source_namespace)) == 0)
                   | (func.length(func.trim(Program.source_key)) == 0))),
               'Программа хранит проверенное пространство и ключ источника.'),
    ]
    if has_facts:
        checks.append(_check('published_group_scope', _count(db, select(func.count()).select_from(GroupFact)
            .join(Publication, Publication.revision_id == GroupFact.revision_id)
            .where(~exists(select(1).select_from(CompetitionGroupProgram).where(
                       CompetitionGroupProgram.group_id == GroupFact.group_id,
                       CompetitionGroupProgram.program_id == GroupFact.program_id,
                       CompetitionGroupProgram.campaign_id == GroupFact.campaign_id))
                   | ~exists(select(1).select_from(CompetitionGroup).where(
                       CompetitionGroup.id == GroupFact.group_id,
                       CompetitionGroup.campaign_id == GroupFact.campaign_id))
                   | ~exists(select(1).select_from(Fact).where(
                       Fact.revision_id == GroupFact.revision_id, Fact.program_id == GroupFact.program_id,
                       Fact.campaign_id == GroupFact.campaign_id)))),
            'Опубликованная связь конкурса подтверждена фактом и той же кампанией.'))

    groups_without_programs = _count(db, select(func.count()).select_from(CompetitionGroup).where(
        ~exists(select(1).select_from(CompetitionGroupProgram).where(
            CompetitionGroupProgram.group_id == CompetitionGroup.id))))
    counts = dict(
        campaigns=_count(db, select(func.count()).select_from(Campaign)),
        programs=_count(db, select(func.count()).select_from(Program)),
        campaignPrograms=_count(db, select(func.count()).select_from(CampaignProgram)),
        competitionGroups=_count(db, select(func.count()).select_from(CompetitionGroup)),
        groupProgramLinks=_count(db, select(func.count()).select_from(CompetitionGroupProgram)),
        groupsWithoutPrograms=groups_without_programs,
        listSources=_count(db, select(func.count()).select_from(Source)),
        publishedLists=_count(db, select(func.count()).select_from(PublishedSnapshot)),
    )
    if has_facts:
        counts.update(
            publishedProgramFacts=_count(db, select(func.count()).select_from(Fact)
                                         .join(Publication, Publication.revision_id == Fact.revision_id)),
            publishedGroupFacts=_count(db, select(func.count()).select_from(GroupFact)
                                       .join(Publication, Publication.revision_id == GroupFact.revision_id)),
        )

    samples = []
    for group, campaign in db.execute(select(CompetitionGroup, Campaign).join(
            Campaign, Campaign.id == CompetitionGroup.campaign_id)
            .order_by(Campaign.year.desc(), CompetitionGroup.id).limit(sample_size)):
        samples.append(dict(
            id=group.id, officialId=group.official_id, campaignId=campaign.id, universityId=campaign.university_id,
            year=campaign.year, level=campaign.level, title=group.title, studyForm=group.study_form,
            funding=group.funding, category=group.category, seats=group.seats,
            programIds=db.scalars(select(CompetitionGroupProgram.program_id)
                .where(CompetitionGroupProgram.group_id == group.id).order_by(CompetitionGroupProgram.program_id)).all(),
            sourceIds=db.scalars(select(Source.id).where(Source.group_id == group.id)
                .order_by(Source.id)).all(),
        ))
    return dict(generatedAt=now.isoformat(), contract='kan-227',
                ready=all(check['status'] == 'pass' for check in checks) and counts['competitionGroups'] > 0,
                checks=checks, counts=counts, samples=dict(groups=samples))


def main(argv=None):
    from app.core.config import Settings
    from app.core.database import make_engine
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', help='Write the JSON report to this file instead of stdout')
    args = parser.parse_args(argv)
    engine = make_engine(Settings.from_env().database_url)
    try:
        with Session(engine) as db:
            if engine.dialect.name == 'postgresql':
                db.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            report = handoff_report(db)
    finally:
        engine.dispose()
    body = json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n'
    if args.output:
        with open(args.output, 'w', encoding='utf-8') as sink:
            sink.write(body)
    else:
        print(body, end='')
    return 0 if report['ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
