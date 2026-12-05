export const favoriteLimit = 100;
export const comparisonLimit = 4;
export const isPublicProgramId = (id: unknown): id is string =>
  typeof id === 'string' && /^[A-Za-z0-9_-]{1,80}$/.test(id);

export function readComparison(search: string) {
  const values = new URLSearchParams(search).getAll('compare');
  if (!values.length) return { ids: [], invalid: false };
  const raw = values[0].split(',');
  const ids = [...new Set(raw.filter(isPublicProgramId))].slice(0, comparisonLimit);
  return { ids, invalid: values.length !== 1 || ids.length !== raw.length };
}

export function comparisonHref(ids: readonly string[]): string {
  return ids.length ? '/app/compare?compare=' + ids.join(',') : '/app/compare';
}
