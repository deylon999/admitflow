import { array, bool, checksum, count, date, identifier, invalid, nullable, object, text, url, year } from '../../shared/api';

export function coverage(value: unknown) {
    const p = object(value);
    return { ...p, catalogUniversities: count(p.catalogUniversities), registeredSources: count(p.registeredSources), freshGroups: count(p.freshGroups), archiveGroups: count(p.archiveGroups), generatedAt: date(p.generatedAt) };
}

function share(value: unknown) {
    if (value === null) return null;
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1 ? value : invalid();
}
function counts(value: unknown) { return Object.fromEntries(Object.entries(object(value)).map(([k, v]) => [k, count(v)])); }
function campaignRow(value: unknown) {
    const x = object(value), branches = object(x.branches);
    const coveredHeads = count(x.coveredHeads), totalHeads = count(x.totalHeads);
    if (coveredHeads > totalHeads) invalid();
    return { ...x, coveredHeads, totalHeads, share: share(x.share), programs: count(x.programs),
        competitionGroups: count(x.competitionGroups), headsWithPartialProgrammes: count(x.headsWithPartialProgrammes),
        headsWithoutVerifiedProgrammes: count(x.headsWithoutVerifiedProgrammes), unmappedPrograms: count(x.unmappedPrograms),
        branches: { ...branches, coveredBranches: count(branches.coveredBranches), programs: count(branches.programs),
            competitionGroups: count(branches.competitionGroups) } };
}
function levelRow(value: unknown) {
    const x = object(value), coveredHeads = count(x.coveredHeads), totalHeads = count(x.totalHeads);
    if (coveredHeads > totalHeads) invalid();
    return { ...x, level: identifier(x.level), coveredHeads, totalHeads, share: share(x.share),
        programs: count(x.programs), competitionGroups: count(x.competitionGroups) };
}
function regionRow(value: unknown) {
    const x = object(value), coveredHeads = count(x.coveredHeads), totalHeads = count(x.totalHeads);
    if (coveredHeads > totalHeads) invalid();
    return { ...x, region: text(x.region), coveredHeads, totalHeads, share: share(x.share) };
}
function programmeCoverage(value: unknown) {
    const p = object(value), target = object(p.targetCampaign), s = object(p.sources);
    return {
        ...p,
        targetCampaign: { ...campaignRow(target), year: year(target.year), requiredHeads: count(target.requiredHeads),
            targetMet: bool(target.targetMet), headsNeeded: count(target.headsNeeded), sourceErrors: count(target.sourceErrors),
            conflictingRecords: count(target.conflictingRecords), unverifiedRecords: count(target.unverifiedRecords),
            unreviewedSources: count(target.unreviewedSources),
            headsWithObservedPendingPublication: count(target.headsWithObservedPendingPublication),
            levels: array(target.levels, levelRow), regions: array(target.regions, regionRow) },
        historicalCampaigns: array(p.historicalCampaigns, v => ({ ...campaignRow(v), year: year(object(v).year) })),
        historicalTotal: campaignRow(p.historicalTotal),
        laterCampaigns: array(p.laterCampaigns, v => ({ ...campaignRow(v), year: year(object(v).year) })),
        sources: { ...s,
            documents: array(s.documents, v => { const x = object(v); return { ...x, documentId: identifier(x.documentId),
                revisionId: identifier(x.revisionId), universityId: identifier(x.universityId), year: year(x.year),
                namespace: text(x.namespace), url: url(x.url), checkedAt: date(x.checkedAt),
                originalSha256: checksum(x.originalSha256), extractorVersion: text(x.extractorVersion),
                verificationStatus: text(x.verificationStatus) }; }),
            archiveSources: array(s.archiveSources, v => { const x = object(v); return { ...x, year: year(x.year),
                universityId: identifier(x.universityId), url: url(x.url), originalSha256: checksum(x.originalSha256),
                checkedAt: date(x.checkedAt) }; }),
            failedSources: array(s.failedSources, v => { const x = object(v); return { ...x, documentId: identifier(x.documentId),
                stage: text(x.stage), error: nullable(x.error, text), diagnostic: text(x.diagnostic),
                originalSha256: nullable(x.originalSha256, checksum), year: nullable(x.year, year),
                universityId: nullable(x.universityId, identifier), url: nullable(x.url, url) }; }),
            awaitingReview: array(s.awaitingReview, v => { const x = object(v); return { ...x, key: identifier(x.key),
                year: year(x.year), universityId: identifier(x.universityId), url: url(x.url),
                observation: nullable(x.observation, o => { const y = object(o); return { ...y, fetchedAt: date(y.fetchedAt),
                    originalSha256: checksum(y.originalSha256), status: text(y.status), note: text(y.note) }; }) }; }),
        },
    };
}
export function nationalCoverage(value: unknown) {
    const p = object(value), d = object(p.denominator), s = object(p.sources), o = object(p.operations), worker = object(o.worker), jobs = object(o.jobs), inputs = object(p.inputs), gaps = object(p.gaps), lists = object(p.lists);
    const denominator = { ...d, total: count(d.total), civil: count(d.civil), departmental: count(d.departmental), abroadExcluded: count(d.abroadExcluded), datasetDate: date(d.datasetDate), sourceUrl: url(d.sourceUrl), rule: text(d.rule) };
    if (denominator.civil + denominator.departmental !== denominator.total) invalid();
    const target = share(p.target);
    if (target === null) invalid();
    const layers = array(p.layers, v => {
        const x = object(v), covered = count(x.covered), total = count(x.total);
        if (covered > total || total !== denominator.total) invalid();
        return { ...x, id: identifier(x.id), title: text(x.title), note: text(x.note), covered, total, share: share(x.share), targetMet: bool(x.targetMet) };
    });
    return {
        ...p, generatedAt: date(p.generatedAt), target, denominator, layers,
        byYear: array(p.byYear, v => { const x = object(v); return { ...x, year: year(x.year), programs: count(x.programs), examRequirements: count(x.examRequirements) }; }),
        gaps: { ...gaps, unmatchedCatalogHeads: count(gaps.unmatchedCatalogHeads), ambiguousCatalogHeads: count(gaps.ambiguousCatalogHeads), registryOnly: count(gaps.registryOnly), branchProgramsNotCounted: count(gaps.branchProgramsNotCounted), headsWithoutPrograms: count(gaps.headsWithoutPrograms) },
        lists: { ...lists, groups: count(lists.groups), freshGroups: count(lists.freshGroups),
            archiveGroups: count(lists.archiveGroups), byYear: lists.byYear === undefined ? [] : array(lists.byYear, entry => {
                const row = object(entry);
                return { year: year(row.year), coveredHeads: count(row.coveredHeads), groups: count(row.groups),
                    liveGroups: count(row.liveGroups), freshGroups: count(row.freshGroups), archiveGroups: count(row.archiveGroups) };
            }) },
        regions: array(p.regions, v => { const x = object(v); return { ...x, region: text(x.region), total: count(x.total), catalog: count(x.catalog), programs: count(x.programs), lists: count(x.lists) }; }),
        sources: { ...s, total: count(s.total), byState: counts(s.byState), problems: array(s.problems, v => { const x = object(v); return { ...x, sourceId: identifier(x.sourceId), university: text(x.university), group: text(x.group), state: text(x.state), domain: text(x.domain) }; }) },
        operations: { ...o, status: text(o.status), worker: { ...worker, state: text(worker.state), lastSeenAt: nullable(worker.lastSeenAt, date) }, jobs: { ...jobs, byState: counts(jobs.byState), overdue: count(jobs.overdue) } },
        inputs: { ...inputs, checksum: checksum(inputs.checksum), registrySha256: checksum(inputs.registrySha256), catalogSha256: checksum(inputs.catalogSha256) },
        programCoverage: p.programCoverage === undefined ? null : programmeCoverage(p.programCoverage),
    };
}
export type NationalCoverage = ReturnType<typeof nationalCoverage>;
export type CoverageLayer = NationalCoverage['layers'][number];
export type ProgrammeCoverage = NonNullable<NationalCoverage['programCoverage']>;
export type ProgrammeCampaign = ProgrammeCoverage['targetCampaign'];
export type ProgrammeLevel = ProgrammeCampaign['levels'][number];
