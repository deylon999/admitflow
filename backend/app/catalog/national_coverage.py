"""National coverage report for operators (KAN-221).

Four layers are measured separately against one denominator, the head
organisations of the accreditation register: presence in the reference
catalog, verified programmes, confirmed examination requirements and imported
competition lists. Branches are never counted as head organisations. Every
number comes from the shipped artifacts or the database; nothing is estimated.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.accreditation_registry import SOURCE_URL as REGISTRY_URL, load_registry
from app.admissions import Campaign, CompetitionGroup, PublishedSnapshot, Source, SourceSnapshot, University
from app.catalog.national_catalog import load_catalog
from app.catalog.program_coverage import DEFAULT_TARGET_YEAR, program_counts, programme_coverage
from app.operations.observability import system_status
from app.catalog.product_catalog import region_key
from app.sources.registry import PRODUCTION_REGISTRY
from app.sources.status import source_status

TARGET = 0.6
PROBLEM_STATES = ('source_error', 'quarantined', 'stale')


def share(covered, total):
    return round(covered / total, 4) if total else None


def layer(key, title, covered, total, note):
    return dict(id=key, title=title, covered=covered, total=total, share=share(covered, total),
                targetMet=bool(total) and 5 * covered >= 3 * total, note=note)


def head_ogrn_by_university(registry, catalog):
    """Catalog university id -> OGRN of a head organisation; branches map to nothing."""
    matched = registry.by_catalog_id
    result = {}
    for row in catalog.institutions:
        if not row.is_branch and row.registry_id in matched and not matched[row.registry_id].abroad:
            result[row.id] = matched[row.registry_id].ogrn
    for org in registry.registry_only:
        result[org.id] = org.ogrn
    return result


def imported_lists(db, registry, *, now):
    """Complete published snapshots with competition and campaign identity."""
    records = []
    for source in db.scalars(select(Source).where(Source.enabled.is_(True)).order_by(Source.id)).all():
        pointer = db.get(PublishedSnapshot, source.id)
        snapshot = db.get(SourceSnapshot, pointer.snapshot_id) if pointer else None
        if not snapshot or not snapshot.complete:
            continue
        group = db.get(CompetitionGroup, source.group_id)
        campaign = db.get(Campaign, group.campaign_id)
        status = source_status(db, source.id, now=now, registry=registry)
        records.append((campaign.year, campaign.university_id, group.id, snapshot.kind,
                        status['state'] if status else 'unknown'))
    return records


def list_coverage(records, to_ogrn):
    def metrics(entries):
        return dict(
            coveredHeads=len({to_ogrn[uid] for _, uid, _, _, _ in entries if uid in to_ogrn}),
            groups=len({group for _, _, group, _, _ in entries}),
            liveGroups=len({group for _, _, group, kind, _ in entries if kind == 'live'}),
            freshGroups=len({group for _, _, group, kind, state in entries if kind == 'live' and state == 'fresh'}),
            archiveGroups=len({group for _, _, group, kind, _ in entries if kind == 'archive'}),
        )

    by_year = {}
    for entry in records:
        by_year.setdefault(entry[0], []).append(entry)
    return metrics(records) | dict(byYear=[dict(year=year, **metrics(entries))
                                           for year, entries in sorted(by_year.items(), reverse=True)])


def sources_report(db, registry, now):
    counts, problems = Counter(), []
    for source in db.scalars(select(Source).order_by(Source.id)).all():
        status = source_status(db, source.id, now=now, registry=registry)
        state = status['state'] if status else 'unknown'
        counts[state] += 1
        if state in PROBLEM_STATES:
            group = db.get(CompetitionGroup, source.group_id)
            university = db.get(University, db.get(Campaign, group.campaign_id).university_id)
            problems.append(dict(sourceId=source.id, university=university.name, group=group.title, state=state,
                                 domain=source.domain, lastCheckedAt=status.get('lastCheckedAt')))
    return dict(total=sum(counts.values()), byState=dict(sorted(counts.items())), problems=problems)


def national_coverage(db, *, now=None, registry_rules=PRODUCTION_REGISTRY, target_year=DEFAULT_TARGET_YEAR):
    now = now or datetime.now(timezone.utc)
    registry, catalog = load_registry(), load_catalog()
    heads = {o.ogrn: o for o in registry.organisations if not o.abroad}
    to_ogrn = head_ogrn_by_university(registry, catalog)
    catalog_region = {r.registry_id: r.region for r in catalog.institutions}
    branch_ids = {r.id for r in catalog.institutions if r.is_branch}

    counts, archive = program_counts(db)
    program_heads, branch_programs, by_year = set(), 0, {}
    for (year, uid, _), count in counts.items():
        ogrn = to_ogrn.get(uid)
        if ogrn is None:
            if uid in branch_ids:
                branch_programs += count.programs
            continue
        program_heads.add(ogrn)
        by_year.setdefault(year, dict(programs=set(), exams=set()))['programs'].add(ogrn)
        if count.exams:
            by_year[year]['exams'].add(ogrn)
    exam_heads = set().union(*(v['exams'] for v in by_year.values())) if by_year else set()

    list_records = imported_lists(db, registry_rules, now=now)
    list_heads = {to_ogrn[uid] for _, uid, _, _, _ in list_records if uid in to_ogrn}

    total = registry.denominator
    catalog_heads = sum(1 for o in heads.values() if o.catalog_registry_id)
    layers = [
        layer('registry', 'Вуз есть в опорном каталоге', catalog_heads, total,
              'Сопоставление каталога MICCEDU с реестром аккредитации. Записи только из реестра не засчитываются.'),
        layer('programs', 'Есть проверенные программы за все годы', len(program_heads), total,
              'Исторический охват. Покрытие целевой кампании считается отдельно.'),
        layer('examRequirements', 'Есть подтверждённые требования ЕГЭ', len(exam_heads), total,
              'Перечень испытаний и минимальные баллы из официального документа вуза, сверенные с его текстом. Только для проверенных программ.'),
        layer('competitionLists', 'Импортирован конкурсный список', len(list_heads), total,
              'Есть опубликованный полный снимок хотя бы одного конкурса. Свежесть показана отдельно.'),
    ]

    regions, head_regions = {}, {}
    for org in heads.values():
        region = catalog_region.get(org.catalog_registry_id) or org.region or 'Регион не указан'
        row = regions.setdefault(region_key(region) or region, dict(region=region, total=0, catalog=0, programs=0, lists=0))
        head_regions[org.ogrn] = region
        row['total'] += 1
        row['catalog'] += bool(org.catalog_registry_id)
        row['programs'] += org.ogrn in program_heads
        row['lists'] += org.ogrn in list_heads

    return dict(
        generatedAt=now.isoformat(), target=TARGET,
        denominator=dict(total=total, civil=total - registry.departmental, departmental=registry.departmental,
                         abroadExcluded=sum(o.abroad for o in registry.organisations), datasetDate=registry.dataset_date.isoformat(),
                         sourceUrl=REGISTRY_URL, archiveSha256=registry.archive_sha256,
                         rule='Головная организация с действующей аккредитацией бакалавриата или специалитета; филиалы считаются вместе с ней.'),
        layers=layers,
        byYear=[dict(year=year, programs=len(v['programs']), examRequirements=len(v['exams']))
                for year, v in sorted(by_year.items(), reverse=True)],
        gaps=dict(unmatchedCatalogHeads=len(registry.unmatched_catalog_heads),
                  ambiguousCatalogHeads=sum(len(v) for v in registry.ambiguous.values()),
                  registryOnly=len(registry.registry_only), branchProgramsNotCounted=branch_programs,
                  headsWithoutPrograms=total - len(program_heads)),
        lists=list_coverage(list_records, to_ogrn),
        regions=sorted(regions.values(), key=lambda r: (-r['total'], r['region'])),
        sources=sources_report(db, registry_rules, now),
        operations=system_status(db, now=now, registry=registry_rules),
        programCoverage=programme_coverage(db, counts, archive, target_year=target_year, heads=heads, to_ogrn=to_ogrn,
            branch_ids=branch_ids, head_regions=head_regions, known_ids=set(catalog.institution_ids) | set(registry.registry_only_ids)),
        inputs=dict(registrySha256=registry.sha256, catalogSha256=catalog.sha256, catalogEdition=catalog.edition,
                    verifiedPrograms=sum(row.programs for row in counts.values()), checksum=None),
    )


def with_checksum(report):
    """Checksum over everything except times, so equal inputs give an equal checksum."""
    stable = {k: v for k, v in report.items() if k not in ('generatedAt', 'operations')}
    stable['sources'] = {k: v for k, v in report['sources'].items() if k != 'problems'}
    stable['inputs'] = {k: v for k, v in report['inputs'].items() if k != 'checksum'}
    body = json.dumps(stable, sort_keys=True, ensure_ascii=False).encode()
    report['inputs']['checksum'] = hashlib.sha256(body).hexdigest()
    return report


def main(argv=None):
    from app.core.config import Settings
    from app.core.database import make_engine
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', help='Write the JSON report to this file instead of stdout')
    parser.add_argument('--target-year', type=int, default=DEFAULT_TARGET_YEAR, choices=range(2000, 2101), metavar='YEAR')
    args = parser.parse_args(argv)
    engine = make_engine(Settings.from_env().database_url)
    try:
        with Session(engine) as db:
            if engine.dialect.name == 'postgresql':
                db.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            report = with_checksum(national_coverage(db, target_year=args.target_year))
    finally:
        engine.dispose()
    body = json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n'
    if args.output:
        with open(args.output, 'w', encoding='utf-8') as sink:
            sink.write(body)
    else:
        print(body, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
