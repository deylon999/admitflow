import { expect, test, type Page } from '@playwright/test';
import favoritePrograms from '../../shared/favorites-reviewed.json' with { type: 'json' };
import { clock, login, register, submitLogin } from './auth-live-support';

test.use({ trace: 'off', screenshot: 'off', video: 'off' });
test.beforeEach(({ browser, browserName }, info) => {
  expect(browser.browserType().name()).toBe(browserName);
  info.annotations.push({ type: 'browser-engine', description: browserName });
  // The account suite shares this schema and exercises registration rate limits.
  clock(2 * 86400);
});

const key = 'admitflow:guest-favorites:v1';
type PublicProgram = typeof favoritePrograms[number];

async function programs(page: Page): Promise<PublicProgram[]> {
  await Promise.all(favoritePrograms.map(async expected => {
    const response = await page.request.get(`/api/v1/catalog/programs/${expected.id}`);
    expect(response.status(), expected.id).toBe(200);
    const row = await response.json();
    expect(row).toMatchObject({
      id: expected.id, programId: expected.programId, campaignId: expected.campaignId,
      title: expected.title, universityId: expected.universityId, year: expected.year,
      code: expected.code, studyForm: expected.studyForm, funding: expected.funding, seats: expected.seats,
      provenance: expected.provenance,
    });
    expect(row.competitionGroups).toEqual(expected.competitionGroups);
  }));
  return favoritePrograms;
}

if (process.env.FAVORITES_TEST_EXTRA_REVIEW) {
  test('PostgreSQL expanded catalogue has at least 50 programs and published competition groups', async ({ page }) => {
    const response = await page.request.get('/api/v1/catalog/programs?limit=50');
    expect(response.status()).toBe(200);
    const result = await response.json();
    expect(result.total).toBeGreaterThanOrEqual(50);
    expect(result.items).toHaveLength(50);
    const targetIds = new Set(favoritePrograms.map(row => row.id));
    expect(result.items.some((row: { id: string; provenance: { kind: string }; competitionGroups: unknown[] }) =>
      !targetIds.has(row.id) && row.provenance.kind === 'admissions' && row.competitionGroups.length > 0,
    )).toBe(true);
    await programs(page);
  });
}

const save = (page: Page, row: PublicProgram) => page.getByRole('button', { name: `В избранное: ${row.title}`, exact: true });
const saved = (page: Page, row: PublicProgram) => page.getByRole('button', { name: `В избранном: ${row.title}`, exact: true });
const links = (page: Page) => page.locator('.af-favorite-row h3 a');
const empty = (page: Page) => page.getByRole('heading', { name: 'В избранном пока ничего нет' });

async function accountList(page: Page) {
  const response = await page.request.get('/api/v1/account/favorites');
  expect(response.ok()).toBe(true);
  return ((await response.json()).items as { publicId: string }[]).map(row => row.publicId);
}

test('PostgreSQL favorites: three guest programs, reload, explicit refusal, transfer, remove and clear', async ({ page }) => {
  test.setTimeout(60_000);
  const [first, second, third] = await programs(page);
  for (const row of [first, second]) {
    const filter = new URLSearchParams({ q: row.title, universityId: row.universityId, year: String(row.year) });
    await page.goto('/programs?' + filter.toString());
    const card = page.getByRole('article').filter({ has: page.locator(`h3 a[href="/programs/${row.id}"]`) });
    await expect(card.getByRole('heading', { name: row.title, exact: true })).toBeVisible();
    await card.getByRole('button', { name: `В избранное: ${row.title}`, exact: true }).click();
  }
  await page.goto(`/programs/${third.id}`);
  await save(page, third).click();
  await page.reload();
  await expect(saved(page, third)).toHaveAttribute('aria-pressed', 'true');
  await page.goto('/app/favorites');
  await expect(links(page)).toHaveCount(3);
  const stored = JSON.stringify([first.id, second.id, third.id]);
  expect(await page.evaluate(k => localStorage.getItem(k), key)).toBe(stored);

  let imports = 0;
  page.on('request', request => {
    if (new URL(request.url()).pathname === '/api/v1/account/favorites/import') imports++;
  });
  const email = 'favorites-transfer@example.org';
  await register(page, email);
  await login(page, email);
  const offer = page.getByRole('heading', { name: 'Перенести гостевое избранное?' });
  await expect(offer).toBeVisible();
  expect(await accountList(page)).toEqual([]);
  await page.getByRole('button', { name: 'Не сейчас' }).click();
  await expect(offer).toHaveCount(0);
  expect(await accountList(page)).toEqual([]);
  expect(await page.evaluate(k => localStorage.getItem(k), key)).toBe(stored);
  expect(imports).toBe(0);

  await page.goto(`/programs/${first.id}`);
  await save(page, first).click();
  await expect(saved(page, first)).toBeVisible();
  expect(await accountList(page)).toEqual([first.id]);
  await page.reload();
  await expect(offer).toBeVisible();
  await page.getByRole('button', { name: 'Перенести в аккаунт' }).click();
  await expect(page.getByText('Перенесено или уже сохранено: 3.')).toBeVisible();
  expect(imports).toBe(1);
  expect(await page.evaluate(k => localStorage.getItem(k), key)).toBeNull();

  await page.goto('/app');
  await expect(page.getByRole('heading', { name: 'Избранные программы' })).toBeVisible();
  await expect(links(page)).toHaveCount(3);
  await page.getByRole('link', { name: 'Открыть избранное ↗' }).click();
  await page.getByRole('button', { name: `Удалить из избранного: ${first.title}` }).click();
  await expect(links(page)).toHaveCount(2);
  expect((await accountList(page)).sort()).toEqual([second.id, third.id].sort());
  await page.getByRole('button', { name: 'Очистить избранное' }).click();
  await expect(empty(page)).toBeVisible();
  expect(await accountList(page)).toEqual([]);
});

test('PostgreSQL favorites: partial import preserves only the untransferred public ID', async ({ page }) => {
  const [first] = await programs(page);
  await page.goto('/faq');
  await page.evaluate(({ storageKey, id }) => {
    localStorage.setItem(storageKey, JSON.stringify([id, 'stale-public-id']));
  }, { storageKey: key, id: first.id });
  const email = 'favorites-partial@example.org';
  await register(page, email);
  await login(page, email);
  await page.getByRole('button', { name: 'Перенести в аккаунт' }).click();
  await expect(page.getByText(/Перенесено или уже сохранено: 1. Недоступно: 1./)).toBeVisible();
  expect(await page.evaluate(k => localStorage.getItem(k), key)).toBe(JSON.stringify(['stale-public-id']));
  expect(await accountList(page)).toEqual([first.id]);
  await page.getByRole('button', { name: 'Повторить перенос' }).click();
  await expect(page.getByText(/Перенесено или уже сохранено: 0. Недоступно: 1./)).toBeVisible();
  expect(await accountList(page)).toEqual([first.id]);
});

test('PostgreSQL favorites: second device, logout, same-tab switch and failed read recovery', async ({ page, browser }) => {
  test.setTimeout(60_000);
  const [first] = await programs(page);
  const owner = 'favorites-owner@example.org', other = 'favorites-other@example.org';
  await register(page, owner);
  await register(page, other);
  await login(page, owner);
  await page.goto(`/programs/${first.id}`);
  await save(page, first).click();
  await expect(saved(page, first)).toBeVisible();
  await page.goto('/app/favorites');
  await expect(links(page)).toHaveText([first.title]);

  const device = await browser.newContext({ baseURL: new URL(page.url()).origin });
  try {
    const secondPage = await device.newPage();
    await login(secondPage, owner);
    await secondPage.goto('/app/favorites');
    await expect(links(secondPage)).toHaveText([first.title]);
  } finally { await device.close(); }

  // Switch through SPA navigation so stale state stays observable in the same document.
  async function openInApp(href: string, label: string) {
    await page.evaluate(({ href, label }) => {
      const link = document.createElement('a');
      link.href = href;
      link.textContent = label;
      document.querySelector('main')!.prepend(link);
    }, { href, label });
    await page.getByRole('link', { name: label, exact: true }).click();
  }
  await openInApp('/auth/login', 'Сменить аккаунт');
  await page.evaluate(title => {
    document.body.dataset.favoriteFlash = 'false';
    const observer = new MutationObserver(() => {
      if (location.pathname === '/app/favorites' && [...document.querySelectorAll('.af-favorite-row h3')]
        .some(node => node.textContent === title)) document.body.dataset.favoriteFlash = 'true';
    });
    observer.observe(document.querySelector('#root')!, { childList: true, subtree: true, characterData: true });
  }, first.title);
  await submitLogin(page, other);
  await expect(page.getByRole('heading', { name: 'Мой аккаунт' })).toBeVisible();
  const favoritesApi = '**/api/v1/account/favorites';
  await page.route(favoritesApi, route => route.abort());
  await openInApp('/app/favorites', 'Избранное другого аккаунта');
  await expect(page.getByRole('heading', { name: 'Не удалось загрузить данные' })).toBeVisible();
  await expect(links(page)).toHaveCount(0);
  await page.unroute(favoritesApi);
  await page.getByRole('button', { name: 'Повторить' }).click();
  await expect(empty(page)).toBeVisible();
  expect(await page.locator('body').getAttribute('data-favorite-flash')).toBe('false');
  expect(await accountList(page)).toEqual([]);

  await page.goto('/app/profile');
  await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
  await expect(page).toHaveURL(/\/auth\/login/);
  await page.goto('/app/favorites');
  await expect(empty(page)).toBeVisible();
  await login(page, owner);
  await page.goto('/app/favorites');
  await expect(links(page)).toHaveText([first.title]);
});

test('PostgreSQL comparison: 2–4 published programs, accessible mobile, history, share and retry', async ({ page, browser }) => {
  const rows = await programs(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/app/compare');
  await expect(page.getByRole('heading', { name: 'Выбери минимум 2 программы' })).toBeVisible();
  const choose = async (row: PublicProgram) => {
    await page.getByRole('searchbox', { name: 'Поиск по названию или коду' }).fill(row.title);
    const choice = page.locator(`input[type="checkbox"][value="${row.id}"]`);
    await expect(choice).toHaveAccessibleName(new RegExp(`^${row.title} · ${row.year}`));
    return choice;
  };
  const table = page.getByRole('table', { name: 'Сравнение программ' });
  const first = await choose(rows[0]);
  await first.focus();
  await page.keyboard.press('Space');
  await expect(first).toBeChecked();
  await (await choose(rows[1])).check();
  await expect(table.getByRole('columnheader')).toHaveCount(3);
  expect(new URL(page.url()).searchParams.get('compare')).toBe(rows.slice(0, 2).map(row => row.id).join(','));
  await (await choose(rows[2])).check();
  await expect(table.getByRole('columnheader')).toHaveCount(4);
  await (await choose(rows[3])).check();
  await expect(table.getByRole('columnheader')).toHaveCount(5);
  await expect(table.getByText('Нет данных').first()).toBeVisible();
  const headers = table.locator('thead th a');
  await expect(headers).toHaveText(rows.map(row => row.title));
  for (const [index, row] of rows.entries()) {
    await expect(headers.nth(index)).toHaveAttribute('href', `/programs/${row.id}`);
    await expect(table.locator('time').nth(index)).toHaveAttribute('datetime', row.provenance.verifiedAt);
    await expect(table.getByRole('link', { name: 'Источник ↗' }).nth(index)).toHaveAttribute('href', row.provenance.url);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  const region = page.getByRole('region', { name: 'Прокручиваемая таблица сравнения' });
  await expect(region).toHaveAttribute('tabindex', '0');
  await region.focus();
  await expect(region).toBeFocused();
  await page.goBack();
  await expect(table.getByRole('columnheader')).toHaveCount(4);
  await page.goForward();
  await expect(table.getByRole('columnheader')).toHaveCount(5);
  await page.reload();
  await expect(table.getByRole('columnheader')).toHaveCount(5);

  const share = await page.getByLabel('Ссылка на сравнение').inputValue();
  const shareContext = await browser.newContext();
  try {
    const guest = await shareContext.newPage();
    await guest.goto(share);
    await expect(guest.getByRole('columnheader')).toHaveCount(5);
  } finally { await shareContext.close(); }

  await page.route('**/api/v1/catalog/compare?**', route => route.abort(), { times: 1 });
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Не удалось загрузить данные' })).toBeVisible();
  await page.getByRole('button', { name: 'Повторить' }).click();
  await expect(table.getByRole('columnheader')).toHaveCount(5);
  await page.goto(`/app/compare?compare=${rows[0].id},unknown`);
  await expect(page.getByRole('heading', { name: 'Запись не найдена' })).toBeVisible();
  await expect(page.getByLabel('Ссылка на сравнение')).toHaveCount(0);
});
