import { programResults } from '../../catalog/decode';
import { ApiError, array, bool, checksum, count, date, identifier, invalid, nullable, object, oneOf, request, text, url, type Decoder } from '../../shared/api';
import { csrfToken } from '../../shared/authDto';
import { EXAM_SUBJECTS } from '../../shared/examSubjects';
import { preferencePayload, publicFilters, publicKeys } from './filters';

export function discoveryResults(value: unknown) {
  const base = programResults(value);
  const root = object(value);
  const regions = root.regions === undefined ? [...new Set(base.items.map(item => item.region))] : array(root.regions, text);
  const ranking = root.ranking === undefined ? [] : array(root.ranking, value => {
    const row = object(value);
    return {
      id: identifier(row.id), status: oneOf(row.status, ['eligible', 'unknown', 'ineligible']),
      matchedRegion: bool(row.matchedRegion), matchedStudyForm: bool(row.matchedStudyForm),
      matchedFunding: bool(row.matchedFunding), hasBudgetSeats: nullable(row.hasBudgetSeats, bool),
      budgetSeats: nullable(row.budgetSeats ?? null, count),
      budgetSeatsMinimum: nullable(row.budgetSeatsMinimum ?? null, count),
      requirementsKnown: row.requirementsKnown === undefined ? row.requirements !== 'missing' : bool(row.requirementsKnown),
      matchedGroupId: nullable(row.matchedGroupId ?? null, identifier),
      matchedGroupTitle: nullable(row.matchedGroupTitle ?? null, text),
      matchedGroupReason: nullable(row.matchedGroupReason ?? null, value =>
        oneOf(value, ['meets-minimums', 'below-minimum', 'insufficient-data', 'unverified-requirements'])),
      requirementsSource: nullable(row.requirementsSource ?? null, value => {
        const source = object(value);
        return { url: url(source.url), sha256: checksum(source.sha256), checkedAt: date(source.checkedAt) };
      }),
      requirements: oneOf(row.requirements, ['missing', 'partial', 'complete']),
      textMatch: nullable(row.textMatch, value => oneOf(value, ['exact', 'prefix', 'title', 'other'])),
      sourceCompleteness: nullable(row.sourceCompleteness, value => oneOf(value, ['partial', 'complete'])),
    };
  });
  if (root.ranking !== undefined && (ranking.length !== base.items.length
      || ranking.some((row, index) => row.id !== base.items[index].id))) invalid();
  const subjectFacets = root.subjectFacets === undefined ? [] : array(root.subjectFacets, value => {
    const facet = object(value);
    return { subject: oneOf(facet.subject, EXAM_SUBJECTS.map(([id]) => id)), count: count(facet.count) };
  });
  if (root.subjectFacets !== undefined && new Set(subjectFacets.map(facet => facet.subject)).size !== EXAM_SUBJECTS.length) invalid();
  return { ...base, regions, ranking, subjectFacets,
    hiddenWithoutRequirements: root.hiddenWithoutRequirements === undefined ? 0 : count(root.hiddenWithoutRequirements),
    personalizationAvailable: root.personalizationAvailable === undefined ? false : bool(root.personalizationAvailable) };
}

export const preferencesPath = 'account/discovery-preferences';

export function savedPreferences(value: unknown) {
  const result = object(value);
  const canSave = bool(result.canSave);
  const updatedAt = nullable(result.updatedAt, date);
  if (result.filters === null) {
    if (updatedAt !== null) invalid();
    return { canSave, filters: null, updatedAt };
  }
  if (!canSave || !updatedAt) invalid();
  const raw = object(result.filters);
  const params = new URLSearchParams();
  for (const key of [...publicKeys, 'subject']) {
    if (key === 'offset' || raw[key] == null || raw[key] === '' || raw[key] === false && (key === 'excludeIneligible' || key === 'includeUnverified')) continue;
    if (key === 'subjects') {
      for (const subject of array(raw[key], text)) params.append(key, subject);
    } else {
      const field = raw[key];
      if (!['string', 'number', 'boolean'].includes(typeof field)) invalid();
      params.set(key, String(field));
    }
  }
  return { canSave, filters: publicFilters(params), updatedAt };
}

export async function changePreferences<T>(method: 'PUT' | 'DELETE', decode: Decoder<T>,
  filters: URLSearchParams, signal: AbortSignal) {
  for (let attempt = 0; ; attempt++) {
    signal.throwIfAborted();
    const token = await request('auth/csrf', csrfToken, { signal, expectedStatus: 200 });
    signal.throwIfAborted();
    try {
      return await request(preferencesPath, decode, {
        method, signal, json: method === 'PUT' ? preferencePayload(filters) : undefined,
        expectedStatus: method === 'PUT' ? 200 : 204, headers: { 'X-CSRF-Token': token },
      });
    } catch (error) {
      if (attempt === 0 && error instanceof ApiError && error.code === 'csrf_invalid') continue;
      throw error;
    }
  }
}
