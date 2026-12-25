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

async function profileConsent(page: Page, targetYear = 2026, score = 93) {
  const headers = { 'X-Requested-With': 'abiturient', Origin: new URL(page.url()).origin };
  const proof = await page.request.get('/api/v1/auth/csrf', { headers });
  expect(proof.status()).toBe(200);
  const result = await page.request.put('/api/v1/account/profile', {
    headers: { ...headers, 'X-CSRF-Token': (await proof.json()).csrfToken },
    data: {
      city: 'Саратовская область', targetYear,
      exams: ['math', 'russian', 'informatics'].map(subject => ({ subject, score })),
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
  await expect(cards(page).first().locator('.af-catalog-source time')).toBeVisible();
  await page.getByRole('button', { name: 'Убрать фильтр Год · 2026' }).click();
  await expect(year(page)).toHaveValue('');
  await page.getByRole('button', { name: 'Сбросить фильтры' }).click();
  await expect(page).toHaveURL(/\/programs$/);
});

test('discovery identifies loading, initial error, stale results and true empty response', async ({ page }) => {
  const endpoint = '**/api/v1/catalog/programs?**';
  let release: () => void = () => undefined;
  const paused = new Promise<void>(resolve => { release = resolve; });
  let mode: 'paused' | 'live' | 'offline' = 'paused';
  await page.route(endpoint, async route => {
    if (mode === 'live') return route.continue();
    if (mode === 'paused') await paused;
    await route.abort();
  });
  await page.goto('/programs');
  await expect(page.getByRole('heading', { name: 'Загрузка данных' })).toBeVisible();
  release();
  await expect(page.getByRole('heading', { name: 'Не удалось загрузить данные' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Ничего не нашлось' })).toHaveCount(0);
  mode = 'live';
  await page.getByRole('button', { name: 'Повторить', exact: true }).click();
  await expect(cards(page).first()).toBeVisible();
  mode = 'offline';
  const failedRefresh = page.waitForEvent('requestfailed', request =>
    new URL(request.url()).pathname === '/api/v1/catalog/programs');
  await page.getByRole('button', { name: 'Обновить результаты' }).click();
  await failedRefresh;
  await expect(page.getByText('Не удалось обновить данные. Показаны предыдущие сведения.')).toBeVisible();
  await expect(cards(page).first()).toBeVisible();
  mode = 'live';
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


const unverified = (page: Page) => page.getByRole('checkbox', { name: 'Показать программы с неподтверждёнными требованиями' });
const hidden = (page: Page) => page.getByText('4 программ скрыто: требования не подтверждены.');

test('published subjects expose facets and unverified counts in a shareable guest search', async ({ page, browser }) => {
  await page.goto('/programs?q=Group+Discovery');
  const subject = page.getByLabel('ПРЕДМЕТ', { exact: true });
  await expect(subject.locator('option')).toHaveCount(12);
  await expect(subject.locator('option[value="math"]')).toHaveText('Математика (профильная) · 4');
  await expect(subject.locator('option[value="informatics"]')).toHaveText('Информатика · 2');
  await subject.selectOption('math');
  await expect(cards(page)).toHaveCount(4);
  await subject.selectOption('informatics');
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText('Group Discovery alpha');
  await cards(page).first().locator('summary').click();
  await expect(cards(page).first()).toContainText(/Конкурсная группа · (?:Low|High) minima/);
  await expect(cards(page).first().getByRole('link', { name: 'Требования ЕГЭ ↗' })).toHaveAttribute('href', 'https://example.org/entrance-rules');
  await expect(hidden(page)).toBeVisible();
  await unverified(page).check();
  await expect(cards(page)).toHaveCount(5);
  await expect(page).toHaveURL(/includeUnverified=true/);
  await page.goBack();
  await expect(unverified(page)).not.toBeChecked();
  await expect(cards(page)).toHaveCount(1);
  await page.goForward();
  await expect(unverified(page)).toBeChecked();
  await page.reload();
  await expect(unverified(page)).toBeChecked();
  await expect(cards(page)).toHaveCount(5);

  await page.getByRole('button', { name: 'Ссылка на подборку' }).click();
  const link = new URL(await page.getByLabel('ПУБЛИЧНАЯ ССЫЛКА').inputValue());
  expect(link.searchParams.getAll('subjects')).toEqual(['math', 'informatics']);
  expect(link.searchParams.get('includeUnverified')).toBe('true');
  const session = await browser.newContext({ baseURL: link.origin });
  try {
    const other = await session.newPage();
    await other.goto(link.href);
    await expect(cards(other)).toHaveCount(5);
    const unverifiedDetails = cards(other).locator('details')
      .filter({ hasText: 'Требования конкурса не подтверждены' }).first();
    await unverifiedDetails.locator('summary').click();
    await expect(unverifiedDetails.getByText('Требования конкурса не подтверждены')).toBeVisible();
    await expect(other.getByText('Соответствует требованиям ЕГЭ')).toHaveCount(0);
  } finally { await session.close(); }

  await page.goto('/programs?q=Group+Discovery&subject=chemistry');
  await expect(page.getByRole('heading', { name: 'Подтверждённых совпадений пока нет' })).toBeVisible();
  await expect(hidden(page)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Ничего не нашлось' })).toHaveCount(0);
  await unverified(page).check();
  await expect(cards(page)).toHaveCount(4);
  await search(page).fill('Непубликуемое направление проверки');
  await expect(page.getByRole('heading', { name: 'Ничего не нашлось' })).toBeVisible();
  await expect(hidden(page)).toHaveCount(0);

  await page.goto('/programs?q=Group+Discovery&subject=math&offset=60');
  await expect(page.getByRole('heading', { name: 'На этой странице нет программ' })).toBeVisible();
  await page.getByRole('button', { name: 'К первой странице' }).click();
  await expect(cards(page)).toHaveCount(4);
});

test('the account picks the eligible group and restores explicit subject preferences', async ({ page }) => {
  test.setTimeout(60_000);
  clock(6 * 86400);
  const email = 'discovery-groups@example.org';
  await register(page, email);
  await login(page, email);
  await profileConsent(page, 2027, 73);
  await page.goto('/programs?q=Group+Discovery&subjects=math,informatics&includeUnverified=true');
  const alpha = cards(page).filter({ hasText: 'Group Discovery alpha' });
  await expect(alpha).toContainText('Соответствует требованиям ЕГЭ');
  await expect(alpha).toContainText('Конкурсная группа · Low minima');
  await expect(alpha).toContainText('Бюджетных мест в одном конкурсе · 21');
  await expect(cards(page).filter({ hasText: 'Group Discovery unknown' })).toContainText('Недостаточно данных для оценки');
  await save(page).click();
  await expect(saved(page)).toBeEnabled();
  await page.goto('/programs');
  await saved(page).click();
  await expect(unverified(page)).toBeChecked();
  await expect(alpha).toContainText('Соответствует требованиям ЕГЭ');
  await page.getByLabel('ФИНАНСИРОВАНИЕ').selectOption('target');
  await expect(alpha).toContainText('Баллы ниже подтверждённых требований');
  await expect(alpha).toContainText('Конкурсная группа · High minima');
  const url = new URL(page.url());
  expect([...url.searchParams.keys()].sort()).toEqual(['funding', 'includeUnverified', 'q', 'subjects', 'subjects']);
});
