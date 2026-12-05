import { expect, test, type Page } from '@playwright/test';
import { clock, login, register } from './auth-live-support';

test.use({ trace: 'off', screenshot: 'off', video: 'off' });
test.beforeEach(({ browser, browserName }, info) => {
  expect(browser.browserType().name()).toBe(browserName);
  info.annotations.push({ type: 'browser-engine', description: browserName });
  clock(4 * 86400);
});

const cards = (page: Page) => page.locator('.af-discovery-result');
const year = (page: Page) => page.getByLabel('ГОД ПОСТУПЛЕНИЯ');
const region = (page: Page) => page.getByLabel('РЕГИОН', { exact: true });
const search = (page: Page) => page.getByPlaceholder('Поиск по названию или коду');
const save = (page: Page) => page.getByRole('button', { name: 'Сохранить фильтры', exact: true });
const saved = (page: Page) => page.getByRole('button', { name: 'Применить сохранённые' });
const preferences = '/api/v1/account/discovery-preferences';

async function profileConsent(page: Page) {
  const headers = { 'X-Requested-With': 'abiturient', Origin: new URL(page.url()).origin };
  const proof = await page.request.get('/api/v1/auth/csrf', { headers });
  expect(proof.status()).toBe(200);
  const result = await page.request.put('/api/v1/account/profile', {
    headers: { ...headers, 'X-CSRF-Token': (await proof.json()).csrfToken },
    data: {
      city: 'Саратовская область', targetYear: 2026,
      exams: ['math', 'russian', 'informatics'].map(subject => ({ subject, score: 93 })),
      consents: { personalData: true },
    },
  });
  expect(result.status()).toBe(200);
}

test('discovery guest on mobile can use keyboard, filters, chips, history and reload', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/programs?score=93&token=unexpected&q=guest%40example.org#unexpected-fragment');
  await expect(page).toHaveURL(/\/programs$/);
  await expect(cards(page).first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);
  await search(page).focus();
  await page.keyboard.press('Tab');
  await expect(region(page)).toBeFocused();
  await year(page).selectOption('2026');
  await expect(page.getByRole('button', { name: 'Убрать фильтр Год · 2026' })).toBeVisible();
  await region(page).selectOption('Саратовская область');
  await page.getByLabel('СОРТИРОВКА').selectOption('name-desc');
  await expect(page).toHaveURL(/sort=name-desc$/);
  await page.goBack();
  await expect(page.getByLabel('СОРТИРОВКА')).toHaveValue('relevance');
  await page.goForward();
  await expect(page.getByLabel('СОРТИРОВКА')).toHaveValue('name-desc');
  await page.reload();
  await expect(year(page)).toHaveValue('2026');
  await expect(region(page)).toHaveValue('Саратовская область');
  await expect(cards(page).first()).toContainText('Недостаточно данных для оценки');
  await expect(cards(page).first().locator('time')).toBeVisible();
  await page.getByRole('button', { name: 'Убрать фильтр Год · 2026' }).click();
  await expect(year(page)).toHaveValue('');
  await page.getByRole('button', { name: 'Сбросить фильтры' }).click();
  await expect(page).toHaveURL(/\/programs$/);
});

test('discovery identifies loading, initial error, stale results and true empty response', async ({ page }) => {
  const endpoint = '**/api/v1/catalog/programs?**';
  let release: () => void = () => undefined;
  const paused = new Promise<void>(resolve => { release = resolve; });
  await page.route(endpoint, async route => { await paused; await route.abort(); });
  await page.goto('/programs');
  await expect(page.getByRole('heading', { name: 'Загрузка данных' })).toBeVisible();
  release();
  await expect(page.getByRole('heading', { name: 'Не удалось загрузить данные' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Ничего не нашлось' })).toHaveCount(0);
  await page.unroute(endpoint);
  await page.getByRole('button', { name: 'Повторить', exact: true }).click();
  await expect(cards(page).first()).toBeVisible();
  await page.route(endpoint, route => route.abort());
  await page.getByRole('button', { name: 'Обновить результаты' }).click();
  await expect(page.getByText('Не удалось обновить данные. Показаны предыдущие сведения.')).toBeVisible();
  await expect(cards(page).first()).toBeVisible();
  await page.unroute(endpoint);
  await search(page).fill('Непубликуемое направление проверки');
  await expect(page.getByRole('heading', { name: 'Ничего не нашлось' })).toBeVisible();
  await expect(page.getByText('Найдено программ · 0')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Не удалось загрузить данные' })).toHaveCount(0);
});

test('discovery confirms consent, explicit save, private profile ranking, share and account switch', async ({ page, browser }) => {
  test.setTimeout(60_000);
  const first = 'discovery-first@example.org';
  await register(page, first);
  await login(page, first);

  let writes = 0;
  page.on('request', request => {
    if (new URL(request.url()).pathname === preferences && request.method() === 'PUT') writes++;
  });
  await page.goto('/programs');
  await expect(page.getByText('Для сохранения нужно согласие на обработку персональных данных.')).toBeVisible();
  await expect(save(page)).toBeDisabled();
  await expect(saved(page)).toHaveCount(0);
  expect(writes).toBe(0);
  await profileConsent(page);
  await page.reload();
  await expect(save(page)).toBeEnabled();

  await year(page).selectOption('2026');
  await region(page).selectOption('Саратовская область');
  await expect(cards(page).first()).toContainText('Соответствует требованиям ЕГЭ');
  await expect(cards(page).first()).toContainText('Совпал регион');
  expect(writes).toBe(0);
  await page.route('**/api/v1/account/discovery-preferences', async route => {
    if (route.request().method() === 'PUT') await route.abort();
    else await route.continue();
  });
  await save(page).click();
  await expect(page.locator('.af-discovery-saved [role="alert"]')).toBeVisible();
  await page.unroute('**/api/v1/account/discovery-preferences');
  await save(page).click();
  await expect(page.getByText('Фильтры сохранены.')).toBeVisible();
  await expect(saved(page)).toBeEnabled();

  await page.reload();
  await expect(year(page)).toHaveValue('2026');
  await expect(region(page)).toHaveValue('Саратовская область');
  await expect(saved(page)).toBeEnabled();
  await page.getByRole('button', { name: 'Сбросить фильтры' }).click();
  await expect(year(page)).toHaveValue('');
  await saved(page).click();
  await expect(year(page)).toHaveValue('2026');
  await expect(region(page)).toHaveValue('Саратовская область');

  await page.getByRole('button', { name: 'Ссылка на подборку' }).click();
  const url = new URL(await page.getByLabel('ПУБЛИЧНАЯ ССЫЛКА').inputValue());
  expect(Object.fromEntries(url.searchParams)).toEqual({ year: '2026', region: 'Саратовская область' });
  const guest = await browser.newContext({ baseURL: url.origin });
  try {
    const other = await guest.newPage();
    await other.goto(url.href);
    await expect(year(other)).toHaveValue('2026');
    await expect(region(other)).toHaveValue('Саратовская область');
    await expect(cards(other).first()).toContainText('Недостаточно данных для оценки');
    await expect(saved(other)).toHaveCount(0);
    expect((await other.request.get(preferences)).status()).toBe(401);
  } finally { await guest.close(); }

  await page.goto('/app/profile');
  await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
  await expect.poll(async () => (await page.request.get(preferences)).status()).toBe(401);
  await page.goto(url.href);
  await expect(cards(page).first()).toContainText('Недостаточно данных для оценки');
  await expect(saved(page)).toHaveCount(0);
  const second = 'discovery-second@example.org';
  await register(page, second);
  await login(page, second);
  await page.goto(url.href);
  await expect(save(page)).toBeDisabled();
  await expect(saved(page)).toHaveCount(0);
  await expect(cards(page).first()).toContainText('Недостаточно данных для оценки');

  await page.goto('/app/profile');
  await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
  await expect.poll(async () => (await page.request.get(preferences)).status()).toBe(401);
  await login(page, first);
  await page.goto('/programs');
  await expect(saved(page)).toBeEnabled();
  await page.getByRole('button', { name: 'Удалить сохранённые фильтры' }).click();
  await expect(page.getByText('Сохранённые фильтры удалены.')).toBeVisible();
  await expect(saved(page)).toHaveCount(0);
});

if (process.env.FAVORITES_TEST_EXTRA_REVIEW) {
  test('discovery paginates independently of expanded KAN-218 catalogue size', async ({ page }) => {
    await page.goto('/programs');
    await expect(cards(page)).toHaveCount(12);
    const count = page.getByText(/Найдено программ ·/).locator('strong');
    const total = Number(await count.textContent());
    expect(total).toBeGreaterThanOrEqual(50);
    const links = () => page.locator('.af-discovery-result h3 a').evaluateAll(nodes => nodes.map(node => node.getAttribute('href')));
    const first = await links();
    await page.getByRole('button', { name: 'Далее', exact: true }).click();
    await expect(page).toHaveURL(/offset=12$/);
    await expect.poll(async () => (await links()).filter(id => !first.includes(id))).toHaveLength(12);
    await expect(cards(page)).toHaveCount(12);
    await expect(count).toHaveText(String(total));
    await page.goBack();
    await expect.poll(links).toEqual(first);
  });
}
