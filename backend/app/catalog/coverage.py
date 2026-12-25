"""Reproducible DB coverage: catalog, reviewed imports and automation differ."""
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.admissions import Campaign, CompetitionGroup, Source
from app.catalog import catalog_size
from app.catalog.accreditation_registry import load_registry, summary as registry_summary
from app.catalog.national_catalog import load_catalog
from app.sources.publishing import binding_for_year, utc
from app.sources.registry import PRODUCTION_REGISTRY
from app.sources.status import adapter_available, snapshot_status, source_status_query


def coverage(db, *, registry=PRODUCTION_REGISTRY, now=None):
    now = now or datetime.now(timezone.utc)
    catalog = load_catalog()
    national = registry_summary(load_registry())
    registered_sources = db.scalar(select(func.count()).select_from(Source))
    sources = source_status_query(
        Campaign.year, Campaign.university_id, CompetitionGroup.coverage,
        CompetitionGroup.rules_version, CompetitionGroup.funding, CompetitionGroup.category,
    ).where(Source.enabled.is_(True))
    reviewed_sources = automatic_sources = imported_sources = imported_rows = 0
    last_imported_at = None
    imported_groups = set()
    imported_universities = set()
    conditional_groups = set()
    automatic_groups = set()
    non_archive_groups = set()
    non_fresh_groups = set()

    for source, snapshot, job, year, university_id, policy, rules_version, funding, category in db.execute(sources):
        binding = binding_for_year(source, year)
        available = adapter_available(registry, binding)
        automatic = policy == 'automatic' and rules_version is not None
        if available:
            reviewed_sources += 1
            automatic_sources += int(automatic)
        if (snapshot is None or not snapshot.complete or not snapshot.normalized_hash
                or snapshot.adapter_version != source.adapter_version):
            continue

        # Published archives also count when their adapter is absent from the registry.
        state, kind, _ = snapshot_status(source, snapshot, job, binding=binding, available=available, now=now)
        imported_sources += 1
        imported_rows += snapshot.row_count
        fetched_at = utc(snapshot.fetched_at)
        if last_imported_at is None or fetched_at > last_imported_at:
            last_imported_at = fetched_at

        group_id = source.group_id
        imported_groups.add(group_id)
        imported_universities.add(university_id)
        if (rules_version == 'listed-consent-v1' and funding == 'budget'
                and category == 'general' and snapshot.seats and snapshot.seats > 0):
            conditional_groups.add(group_id)
        if kind != 'archive':
            non_archive_groups.add(group_id)
        if automatic:
            automatic_groups.add(group_id)
            if state != 'fresh':
                non_fresh_groups.add(group_id)

    return dict(
        catalogUniversities=catalog_size(db),
        registryTotal=len(catalog.institutions),
        registryEdition=catalog.edition,
        registeredSources=registered_sources,
        reviewedSources=reviewed_sources,
        importedSources=imported_sources,
        importedGroups=len(imported_groups),
        importedUniversities=len(imported_universities),
        importedRows=imported_rows,
        archiveImportedGroups=len(imported_groups - non_archive_groups),
        conditionalGroups=len(conditional_groups),
        lastImportedAt=last_imported_at,
        automaticSources=automatic_sources,
        publishedGroups=len(automatic_groups),
        freshGroups=len(automatic_groups - non_fresh_groups),
        archiveGroups=len(automatic_groups - non_archive_groups),
        nationalTotal=national['denominator'],
        national=national,
        generatedAt=now,
    )
