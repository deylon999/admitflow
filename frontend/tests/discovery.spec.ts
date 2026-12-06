import { expect, test } from '@playwright/test';
import searchCases from '../../shared/discovery-search-cases.json' with { type: 'json' };
import { catalogHref, preferencePayload, publicFilters } from '../src/features/discovery/filters';

test('discovery URL round-trips public filters and removes private and invalid keys', () => {
  const input = new URLSearchParams({
    q: '  Прикладная   информатика ', region: 'Саратовская область', year: '02026',
    funding: 'contract', sort: 'name-desc', offset: '012', email: 'person@example.org',
    userId: 'private-id', score: '99', city: 'Из профиля', token: 'private-token', limit: '50',
    universityId: 'private-user-id',
  });
  input.append('subjects', 'informatics');
  input.append('subjects', 'math');
  input.append('subject', 'Математика');
  input.append('subjects', 'unmapped');
  const canonical = publicFilters(input);
  const shared = new URL(catalogHref(canonical), 'http://example.org');
  expect(shared.pathname).toBe('/programs');
  expect([...shared.searchParams]).toEqual([...canonical]);
  expect(Object.fromEntries(shared.searchParams)).toMatchObject({
    q: 'Прикладная информатика', region: 'Саратовская область',
    funding: 'paid', sort: 'name-desc', offset: '12', year: '2026',
  });
  expect(shared.searchParams.getAll('subjects')).toEqual(expect.arrayContaining(['math', 'informatics']));
  expect(shared.searchParams.getAll('subjects')).toHaveLength(2);
  for (const key of ['email', 'userId', 'score', 'city', 'token', 'limit', 'universityId']) {
    expect(shared.searchParams.has(key)).toBe(false);
  }
  expect(preferencePayload(canonical)).toEqual({
    q: 'Прикладная информатика', region: 'Саратовская область', year: 2026,
    funding: 'paid', sort: 'name-desc', subjects: canonical.getAll('subjects'),
  });
});

test('share and save keep public programme codes and exclude common private search input', () => {
  for (const q of ['person@example.org', '90 91 89', '90. 91. 89', 'abcdefghijklmnopqrstuv', '12345678901234567']) {
    const input = new URLSearchParams({ q });
    expect(catalogHref(input)).toBe('/programs');
    expect(preferencePayload(input)).toEqual({});
  }
  expect(preferencePayload(new URLSearchParams('q=09.03.01&hasBudgetSeats=false&minBudgetSeats=2&excludeIneligible=true')))
    .toEqual({ q: '09.03.01', hasBudgetSeats: false, minBudgetSeats: 2, excludeIneligible: true });
});


test('the shared privacy cases apply to both public URLs and save payloads', () => {
  for (const q of searchCases.reject) {
    const input = new URLSearchParams({ q });
    expect(catalogHref(input), q).toBe('/programs');
    expect(preferencePayload(input), q).toEqual({});
  }
  for (const q of searchCases.accept) {
    const input = new URLSearchParams({ q, subjects: 'math,informatics', includeUnverified: 'true' });
    const parsed = new URL(catalogHref(input), 'http://example.org');
    expect(parsed.searchParams.get('q')).toBe(q);
    expect(parsed.searchParams.getAll('subjects')).toEqual(['math', 'informatics']);
    expect(preferencePayload(parsed.searchParams)).toEqual({ q, subjects: ['math', 'informatics'], includeUnverified: true });
  }
});
