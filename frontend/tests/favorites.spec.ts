import { expect, test } from '@playwright/test';
import fashion from '../../docs/sources/program-catalog/response-proposal.json' with { type: 'json' };
import { comparisonHref, readComparison } from '../src/features/favorites/selection';

const key = 'admitflow:guest-favorites:v1';
const title = fashion.title;

test('comparison URL decodes once, bounds cardinality and rejects invalid IDs', () => {
  expect(readComparison('?compare=ab%2Ccd-1')).toEqual({ ids: ['ab', 'cd-1'], invalid: false });
  expect(readComparison('?compare=ab,ab,cd,ef,gh,ij')).toEqual({ ids: ['ab', 'cd', 'ef', 'gh'], invalid: true });
  expect(readComparison('?compare=ab,%252F,%E0%A4%A&compare=other')).toEqual({ ids: ['ab'], invalid: true });
  expect(readComparison('?compare=')).toEqual({ ids: [], invalid: true });
  expect(comparisonHref(['ab', 'cd'])).toBe('/app/compare?compare=ab,cd');
});

test('guest storage recovers from malformed data and keeps only public IDs after reload', async ({ page }) => {
  await page.route('**/api/v1/auth/session', route => route.fulfill({ status: 401, json: { code: 'not_authenticated' } }));
  await page.route(`**/api/v1/catalog/programs/${fashion.id}`, route => route.fulfill({ json: fashion }));
  await page.goto('/faq');
  await page.evaluate(storageKey => localStorage.setItem(storageKey, '{bad-json'), key);
  await page.goto(`/programs/${fashion.id}`);
  const favorite = page.getByRole('button', { name: `В избранное: ${title}` });
  await expect(page.getByText('Не удалось прочитать гостевое избранное.')).toBeVisible();
  await favorite.click();
  await expect.poll(() => page.evaluate(storageKey => localStorage.getItem(storageKey), key)).toBe(JSON.stringify([fashion.id]));
  await page.reload();
  await expect(page.getByRole('button', { name: `В избранном: ${title}` })).toHaveAttribute('aria-pressed', 'true');
  await page.goto('/app/favorites');
  await expect(page.getByRole('link', { name: title, exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Очистить избранное' }).click();
  await expect(page.getByRole('heading', { name: 'В избранном пока ничего нет' })).toBeVisible();
  expect(await page.evaluate(storageKey => localStorage.getItem(storageKey), key)).toBeNull();
});

test('guest storage denial keeps the current tab usable with an explicit warning', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('Denied', 'SecurityError'); } });
  });
  await page.route('**/api/v1/auth/session', route => route.fulfill({ status: 401, json: { code: 'not_authenticated' } }));
  await page.route(`**/api/v1/catalog/programs/${fashion.id}`, route => route.fulfill({ json: fashion }));
  await page.goto(`/programs/${fashion.id}`);
  await page.getByRole('button', { name: `В избранное: ${title}` }).click();
  await expect(page.getByRole('button', { name: `В избранном: ${title}` })).toBeVisible();
  await expect(page.getByText(/Хранилище браузера недоступно/)).toBeVisible();
});

test('stale guest program can be removed without clearing other localStorage', async ({ page }) => {
  await page.route('**/api/v1/auth/session', route => route.fulfill({ status: 401, json: { code: 'not_authenticated' } }));
  await page.goto('/faq');
  await page.evaluate(storageKey => {
    localStorage.setItem(storageKey, JSON.stringify(['stale-program']));
    localStorage.setItem('test-other-namespace', 'keep');
  }, key);
  await page.goto('/app/favorites');
  await expect(page.getByRole('heading', { name: 'Программа недоступна' })).toBeVisible();
  await page.getByRole('button', { name: 'Удалить недоступную программу' }).click();
  await expect(page.getByRole('heading', { name: 'В избранном пока ничего нет' })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('test-other-namespace'))).toBe('keep');
});
