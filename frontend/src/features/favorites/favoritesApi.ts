import { examRequirements, program, provenance } from '../../catalog/decode';
import { ApiError, array, count, date, invalid, nullable, object, oneOf, request, text, year, type Decoder } from '../../shared/api';
import { csrfToken, noContent } from '../../shared/authDto';
import { favoriteLimit, isPublicProgramId } from './selection';

const base = 'account/favorites';
function publicId(value: unknown): string {
  return isPublicProgramId(value) ? value : invalid();
}

export function favoriteList(value: unknown) {
  const root = object(value);
  const items = array(root.items, value => {
    const item = object(value);
    const id = publicId(item.publicId), programId = publicId(item.programId);
    const entry = nullable(item.program, program);
    if (entry && (entry.id !== id || entry.programId !== programId || entry.provenance.kind !== 'admissions')) invalid();
    return { id, programId, createdAt: date(item.createdAt), program: entry };
  });
  const limit = count(root.limit);
  if (limit !== favoriteLimit || items.length > limit || new Set(items.map(item => item.programId)).size !== items.length) invalid();
  return { items, limit };
}

export function comparison(value: unknown, ids: readonly string[]) {
  const items = array(object(value).items, value => {
    const item = object(value);
    const source = provenance(item.provenance);
    if (source.kind !== 'admissions' || !source.originalSha256) invalid();
    return {
      id: publicId(item.id), universityName: text(item.universityName), title: text(item.title), year: year(item.year),
      code: nullable(item.code, text), studyForm: nullable(item.studyForm, text), funding: nullable(item.funding, text),
      seats: nullable(item.seats, count), region: nullable(item.region, text),
      examRequirements: nullable(item.examRequirements, examRequirements), provenance: source,
      sourceCompleteness: oneOf(item.sourceCompleteness, ['partial', 'complete']),
      verificationStatus: oneOf(item.verificationStatus, ['verified']),
    };
  });
  if (items.length !== ids.length || items.some((item, index) => item.id !== ids[index])) invalid();
  return items;
}

async function change<T>(path: string, method: 'PUT' | 'DELETE' | 'POST', decode: Decoder<T>,
  signal: AbortSignal, json?: { programIds: string[] }) {
  for (let attempt = 0; ; attempt++) {
    signal.throwIfAborted();
    const token = await request('auth/csrf', csrfToken, { signal, expectedStatus: 200 });
    signal.throwIfAborted();
    try {
      return await request(path, decode, {
        method, json, signal, expectedStatus: method === 'POST' ? 200 : 204, headers: { 'X-CSRF-Token': token },
      });
    } catch (error) {
      if (attempt === 0 && error instanceof ApiError && error.code === 'csrf_invalid') continue;
      throw error;
    }
  }
}

export const setFavorite = (id: string, signal: AbortSignal) =>
  change(`${base}/${encodeURIComponent(id)}`, 'PUT', noContent, signal);
export const deleteFavorite = (programId: string, signal: AbortSignal) =>
  change(`${base}/${encodeURIComponent(programId)}`, 'DELETE', noContent, signal);
export const clearFavorites = (signal: AbortSignal) =>
  change(base, 'DELETE', noContent, signal);

export type ImportOutcome = { id: string; status: 'added' | 'already_saved' | 'unavailable' | 'limit_reached' };

export function importGuestFavorites(ids: string[], signal: AbortSignal) {
  return change(base + '/import', 'POST', value => {
    const root = object(value);
    const items: ImportOutcome[] = array(root.items, value => {
      const row = object(value);
      return { id: publicId(row.publicId), status: oneOf(row.status, ['added', 'already_saved', 'unavailable', 'limit_reached']) };
    });
    const expected = [...new Set(ids)];
    if (root.limit !== favoriteLimit || items.length !== expected.length
        || items.some((row, index) => row.id !== expected[index])) invalid();
    return items;
  }, signal, { programIds: ids });
}
