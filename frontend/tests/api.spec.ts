import { test, expect } from '@playwright/test';
const record = { id: 'subscription-real-id', createdAt: '2026-11-01T00:00:00Z', group: { id: 'source-group', title: 'Архивный конкурс', universityName: 'Проверенный вуз', year: 2026, seats: 12, sourceUrl: 'https://example.org/list', dataKind: 'archive' } };
for (const status of [400, 401, 403, 404, 409, 410, 422, 429, 500])
    test(`subscriptions ${status}: no demo fallback and retry`, async ({ page }) => { let fail = true; let starts = 0; await page.route('**/api/v1/session', route => { starts++; return route.fulfill({ status: 204 }); }); await page.route('**/api/v1/subscriptions', route => route.fulfill(fail ? { status, json: { detail: 'raw internal error' } } : { json: [] })); await page.goto('/app/watchlist'); await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByText('Направлений пока нет', { exact: true })).toHaveCount(0); await expect(page.locator('.af-program-card')).toHaveCount(0); expect(starts).toBe(0); fail = false; await page.getByRole('button', { name: status === 401 ? 'Начать гостевую сессию' : 'Повторить', exact: true }).click(); await expect(page.getByText('Направлений пока нет', { exact: true })).toBeVisible(); expect(starts).toBe(status === 401 ? 1 : 0); });
for (const body of [null, {}, [{ id: 'broken' }]])
    test(`malformed subscriptions ${JSON.stringify(body)} is error not empty`, async ({ page }) => { await page.route('**/api/v1/subscriptions', route => route.fulfill({ contentType:'application/json', body: JSON.stringify(body) })); await page.goto('/app/watchlist'); await expect(page.getByRole('alert')).toContainText('Не удалось проверить'); await expect(page.getByText('Направлений пока нет', { exact: true })).toHaveCount(0); });
test('network failure is retryable; real IDs open and delete succeeds only after server confirmation', async ({ page }) => { let fail = true, deleted = false; await page.route('**/api/v1/subscriptions', route => fail ? route.abort('failed') : route.fulfill({ json: deleted ? [] : [record] })); await page.route('**/api/v1/subscriptions/subscription-real-id', route => { deleted = true; return route.fulfill({ status: 204 }); }); await page.goto('/app/watchlist'); await expect(page.getByRole('alert')).toBeVisible(); fail = false; await page.getByRole('button', { name: 'Повторить', exact: true }).click(); await page.getByRole('link', { name: 'Открыть конкурс', exact: false }).click(); await expect(page).toHaveURL(/subscription-real-id$/); await expect(page.getByRole('heading', { name: 'Архивный конкурс' })).toBeVisible(); page.once('dialog', d => d.accept()); await page.getByRole('button', { name: 'Удалить подписку' }).click(); await expect(page.getByRole('status').filter({hasText:'Подписка удалена'})).toBeVisible(); await expect(page.getByRole('heading', { name: 'Запись не найдена' })).toBeVisible(); });
test('owner change discards cards and later 401 keeps private data hidden', async ({ page }) => { let status = 200; await page.route('**/api/v1/subscriptions', r => r.fulfill(status === 200 ? { json: [record] } : { status, json: {} })); await page.goto('/app/watchlist'); await expect(page.getByText('Проверенный вуз')).toBeVisible(); status = 503; await page.evaluate(() => dispatchEvent(new StorageEvent('storage', { key: 'admitflow-session-change' }))); await expect(page.getByRole('alert')).toBeVisible(); status = 401; await page.getByRole('button', { name: 'Повторить', exact: true }).click(); await expect(page.getByRole('alert')).toContainText('гостевой'); await expect(page.getByText('Проверенный вуз')).toHaveCount(0); });
test('catalog invalid DTO and HTML errors never render fake university', async ({ page }) => { await page.route('**/api/v1/catalog/universities?**', r => r.fulfill({ json: { items: [{ id: 'x' }], total: 1, nextOffset: null, regions: [], registryEdition: 2025 } })); await page.goto('/universities'); await expect(page.getByRole('alert')).toContainText('Не удалось проверить'); await expect(page.locator('.af-program-card')).toHaveCount(0); });
test('unsupported forecast requires explicit demo and can leave demo', async ({ page }) => { await page.goto('/app/forecast/example'); await expect(page.getByRole('heading', { name: 'Функция пока не подключена' })).toBeVisible(); await expect(page.locator('.af-spotlight')).toHaveCount(0); await page.getByRole('link', { name: 'Посмотреть демо интерфейса' }).click(); await expect(page.getByRole('heading', { name: 'Демонстрация интерфейса' })).toBeVisible(); await expect(page.locator('.af-spotlight')).toContainText('74%'); await page.getByRole('link', { name: 'Выйти из демо' }).click(); await expect(page.locator('.af-spotlight')).toHaveCount(0); });
test('lookup save retains token and input on failed save, retries real confirmation', async ({ page }) => { let saves = 0; await page.route('**/api/v1/groups?**', r => r.fulfill({ json: { items: [{ id: 'group', title: 'Подтверждённый конкурс', universityName: 'Вуз', year: 2026, sourceId: 'source', lookupAvailable: true }], total: 1, nextCursor: null } })); await page.route('**/api/v1/sources/source/lookup', r => r.fulfill({ json: { found: true, group: { title: 'Подтверждённый конкурс', year: 2026 }, candidate: { officialRank: 7 }, confirmationToken: 'test-token', expiresAt: '2030-01-01T00:00:00Z' } })); await page.route('**/api/v1/subscriptions', r => { if (r.request().method() === 'GET') return r.fulfill({ json: [{ ...record, id: 'saved-id' }] }); saves++; expect(r.request().postDataJSON()).toEqual({ confirmationToken: 'test-token' }); return r.fulfill(saves === 1 ? { status: 503, json: {} } : { status: 201, json: { id: 'saved-id', createdAt: '2026-11-10T00:00:00Z' } }); }); await page.goto('/app/watchlist/add'); await page.getByRole('button', { name: 'Выбрать', exact: true }).click(); await page.getByLabel('Публичный код в списке').fill('123-45'); await page.getByRole('button', { name: 'Найти запись', exact: true }).click(); await expect(page.getByText(/Номер в официальном списке: 7/)).toBeVisible(); await page.getByRole('button', { name: 'Подтвердить и сохранить' }).click(); await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByLabel('Публичный код в списке')).toHaveValue('123-45'); await expect(page.getByText('Сервер подтвердил сохранение подписки.')).toHaveCount(0); await page.getByRole('button', { name: 'Подтвердить и сохранить' }).click(); await expect(page.getByText('Сервер подтвердил сохранение подписки.')).toBeVisible(); expect(saves).toBe(2); await expect(page.getByRole('link', { name: 'Открыть направление' })).toHaveAttribute('href', '/app/watchlist/saved-id'); await page.getByRole('link', { name: 'Открыть направление' }).click(); await expect(page.getByRole('heading', { name: 'Архивный конкурс' })).toBeVisible(); });

test('background refresh keeps dated data on server failure and drops it on 401',async({page})=>{let status=200;await page.route('**/api/v1/subscriptions',r=>r.fulfill(status===200?{json:[record]}:{status,json:{}}));await page.goto('/app/watchlist');await expect(page.getByText('Проверенный вуз')).toBeVisible();status=503;await page.getByRole('button',{name:'Обновить',exact:true}).click();await expect(page.getByRole('alert')).toContainText('Показаны предыдущие сведения');await expect(page.getByText('Проверенный вуз')).toBeVisible();status=401;await page.getByRole('button',{name:'Повторить',exact:true}).click();await expect(page.getByRole('alert')).toContainText('гостевой');await expect(page.getByText('Проверенный вуз')).toHaveCount(0);});
test('native guest API starts only on request and exposes actual empty history',async({page})=>{await page.goto('/app/watchlist');await page.getByRole('button',{name:'Начать гостевую сессию'}).click();await expect(page.getByRole('heading',{name:'Направлений пока нет'})).toBeVisible();await page.locator('.af-sidebar').getByRole('link',{name:'История',exact:false}).click();await expect(page.getByRole('heading',{name:'Нет сохранённых конкурсов'})).toBeVisible(); const cleanup = await page.request.delete('/api/v1/session', { headers: { 'X-Requested-With': 'abiturient', Origin: new URL(page.url()).origin } }); expect(cleanup.status()).toBe(204); });

test('unexpected success-shaped delete response is not an acknowledged deletion',async({page})=>{await page.route('**/api/v1/subscriptions',r=>r.fulfill({json:[record]}));await page.route('**/api/v1/subscriptions/subscription-real-id',r=>r.fulfill({status:200,json:{detail:'not a deletion acknowledgement'}}));await page.goto('/app/watchlist');await expect(page.getByText('Проверенный вуз')).toBeVisible();page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Удалить подписку'}).click();await expect(page.getByRole('alert')).toContainText('Не удалось проверить');await expect(page.getByText('Подписка удалена.',{exact:true})).toHaveCount(0);await expect(page.getByText('Проверенный вуз')).toBeVisible();});

const competitionInfo = { groupId: 'g1', title: '09.03.04 Программная инженерия', universityId: 'u1', universityName: 'Проверенный вуз', year: 2026, level: 'bachelor', studyForm: 'full-time', funding: 'budget', category: 'general', sourceState: 'archived',
  snapshot: { id: 's2', fetchedAt: '2026-11-03T10:00:00+00:00', sourceUpdatedAt: null, kind: 'archive', rowCount: 120, complete: true, seats: 16, sourceUrl: 'https://example.org/list' },
  warnings: ['archive', 'priorities_not_published'], prioritiesPublished: false, consentPublished: true, myRank: 3,
  history: [{ id: 's2', fetchedAt: '2026-11-03T10:00:00+00:00', rowCount: 120, seats: 16, published: true }, { id: 's1', fetchedAt: '2026-11-01T10:00:00+00:00', sourceUpdatedAt: '2026-10-30T09:00:00+00:00', rowCount: 118, seats: 16, published: false }] };
const competitionRow = (rank: number) => ({ officialRank: rank, score: String(300 - rank), consent: rank % 2 === 0, priority: null, participation: rank === 2 ? 'withdrawn' : 'active', mine: rank === 3 });

test('competition list shows the official order, own row and honest warnings', async ({ page }) => {
  const queries: string[] = [];
  await page.route('**/api/v1/competitions/g1', r => r.fulfill({ json: competitionInfo }));
  await page.route('**/api/v1/competitions/g1/rows?**', r => {
    const url = new URL(r.request().url()); queries.push(url.search);
    const offset = Number(url.searchParams.get('offset') ?? 0);
    const from = Number(url.searchParams.get('rankFrom') ?? 1) + offset;
    return r.fulfill({ json: { items: Array.from({ length: 50 }, (_, i) => competitionRow(from + i)), total: 120, nextOffset: offset + 50 < 120 ? offset + 50 : null } });
  });
  await page.goto('/app/competitions/g1');
  await expect(page.locator('h1')).toContainText('Программная инженерия');
  await expect(page.locator('.af-metric').first()).toContainText('3');
  await expect(page.locator('.af-competition-warnings')).toContainText('Архивный список');
  await expect(page.locator('.af-competition-warnings')).toContainText('не публикует приоритеты');
  await expect(page.locator('thead th')).toHaveText(['№', 'Баллы', 'Согласие', 'Участие']);
  await expect(page.locator('tbody tr.is-me')).toHaveCount(1);
  await expect(page.locator('tbody tr.is-me')).toContainText('Вы');
  await expect(page.locator('tbody tr').nth(1)).toContainText('Отозвал');
  await page.getByRole('button', { name: 'Согласие есть', exact: true }).click();
  await expect.poll(() => queries.at(-1)).toContain('consent=yes');
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  await expect.poll(() => queries.at(-1)).toContain('offset=50');
  await page.getByLabel('Перейти к месту').fill('100');
  await expect.poll(() => queries.at(-1)).toContain('rankFrom=100');
  await expect.poll(() => queries.at(-1)).toContain('offset=0');
  await expect(page.locator('.af-info-row').filter({ hasText: 'показан' })).toContainText('120 строк');
  await expect(page.locator('.af-info-row').filter({ hasText: 'источник обновлён' }).locator('time').last()).toHaveAttribute('datetime', '2026-10-30T09:00:00+00:00');
  await expect(page.locator('.af-info-row').filter({ hasText: 'показан' })).not.toContainText('источник обновлён');
  await expect(page.getByText('строк +2 · мест 0')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Официальный список ↗' })).toHaveAttribute('href', 'https://example.org/list');
  await expect(page).toHaveURL(/rankFrom=100/);
  await page.reload();
  await expect(page.getByLabel('Перейти к месту')).toHaveValue('100');
  await expect.poll(() => queries.at(-1)).toContain('consent=yes');
  await page.goBack();
  await expect(page.getByLabel('Перейти к месту')).toHaveValue('');
  await expect.poll(() => queries.at(-1)).toContain('offset=50');
});

test('competition rows with identifiers are rejected instead of rendered', async ({ page }) => {
  await page.route('**/api/v1/competitions/g1', r => r.fulfill({ json: competitionInfo }));
  await page.route('**/api/v1/competitions/g1/rows?**', r => r.fulfill({ json: { items: [{ ...competitionRow(1), candidateKey: 'secret' }], total: 1, nextOffset: null } }));
  await page.goto('/app/competitions/g1');
  await expect(page.locator('tbody tr')).toHaveCount(0);
  await expect(page.getByText('secret')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Повторить/ }).first()).toBeVisible();
});

test('competitors page shows aggregates above the guest only', async ({ page }) => {
  await page.route('**/api/v1/competitions/g1', r => r.fulfill({ json: competitionInfo }));
  await page.route('**/api/v1/competitions/g1/summary', r => r.fulfill({ json: { total: 120, seats: 16, byConsent: { yes: 60, no: 50, unknown: 10 },
    byParticipation: { unknown: 0, active: 118, withdrawn: 2, enrolled: 0 }, priorityKnown: 0, priorityFirst: 0, scoreKnown: 120,
    scoreBins: [{ lower: 180, upper: 190, count: 4 }, { lower: 190, upper: 200, count: 12 }], myRank: 3,
    aboveMe: { total: 2, consentYes: 1, consentNo: 1, consentUnknown: 0, withdrawn: 1, priorityFirst: 0 }, warnings: ['archive'] } }));
  await page.goto('/app/competitions/g1/competitors');
  await expect(page.locator('.af-spotlight strong')).toHaveText('2');
  await expect(page.locator('.af-info-row').filter({ hasText: 'Отозвали заявление' })).toContainText('1');
  await expect(page.locator('.af-score-bins > div')).toHaveCount(2);
  await expect(page.getByText('Источник не публикует приоритеты.')).toBeVisible();
});

test('competitions index lists imported lists only', async ({ page }) => {
  const group = (id: string, coverage: string) => ({ id, title: `Конкурс ${id}`, universityId: 'u', universityName: 'Вуз', parentUniversityId: null, year: 2026, level: 'bachelor', studyForm: 'full-time', funding: 'budget', category: 'general', seats: 10, coverage, sourceId: coverage === 'manual' ? null : 's', sourceUrl: null, lookupAvailable: coverage !== 'manual' });
  await page.route('**/api/v1/groups?**', r => r.fulfill({ json: { items: [group('a', 'archive'), group('m', 'manual'), group('x', 'automatic')], total: 3, nextCursor: null, facets: {} } }));
  await page.goto('/app/competitions');
  await expect(page.locator('.af-program-card')).toHaveCount(2);
  await expect(page.locator('.af-program-card').first().getByRole('link').first()).toHaveAttribute('href', '/app/competitions/a');
});

test('groups pagination reaches imported lists beyond a manual first page and survives reload/history', async ({ page }) => {
  const queries: string[] = [];
  await page.route('**/api/v1/groups?**', route => {
    const after = new URL(route.request().url()).searchParams.get('after');
    queries.push(after ?? '');
    return route.fulfill({ json: { items: [{ id: after ? 'imported' : 'manual', title: after ? 'Импортированная группа' : 'Ручная группа', universityName: 'Вуз', year: 2026, seats: null, coverage: after ? 'archive' : 'manual' }], total: 51, nextCursor: after ? null : 'cursor-50' } });
  });
  await page.goto('/app/competitions');
  await expect(page.getByText('На этой странице списков нет', { exact: true })).toBeVisible();
  await expect(page.getByText('Ни один конкурсный список ещё не импортирован.')).toHaveCount(0);
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  await expect(page).toHaveURL(/after=cursor-50/);
  await expect(page.locator('.af-program-card')).toHaveCount(1);
  await page.reload();
  await expect(page.locator('.af-program-card')).toContainText('Импортированная группа');
  await page.goBack();
  await expect(page.getByText('На этой странице списков нет', { exact: true })).toBeVisible();
  expect(queries).toContain('cursor-50');
});

test('competitors metadata failure is visible even if summary succeeded', async ({ page }) => {
  await page.route('**/api/v1/competitions/g1', route => route.fulfill({ status: 500, json: {} }));
  await page.route('**/api/v1/competitions/g1/summary', route => route.fulfill({ json: { total: 0, seats: null, byConsent: { yes: 0, no: 0, unknown: 0 }, byParticipation: { unknown: 0, active: 0, withdrawn: 0, enrolled: 0 }, priorityKnown: 0, priorityFirst: 0, scoreKnown: 0, scoreBins: [], myRank: null, aboveMe: null, warnings: [] } }));
  await page.goto('/app/competitions/g1/competitors');
  await expect(page.getByRole('alert')).toContainText('Не удалось загрузить данные');
  await expect(page.locator('.af-spotlight')).toHaveCount(0);
});

test('direct add offers explicit guest recovery and never repeats POST automatically', async ({ page }) => {
  let lookups = 0, sessions = 0;
  await page.route('**/api/v1/groups?**', route => route.fulfill({ json: { items: [{ id: 'group', title: 'Тестовый конкурс', universityName: 'Вуз', year: 2026, sourceId: 'source', lookupAvailable: true }], total: 1, nextCursor: null } }));
  await page.route('**/api/v1/sources/source/lookup', route => { lookups++; return route.fulfill({ status: 401, json: {} }); });
  await page.route('**/api/v1/session', route => { sessions++; return route.fulfill({ status: 204 }); });
  await page.goto('/app/watchlist/add');
  await page.getByRole('button', { name: 'Выбрать', exact: true }).click();
  await page.getByLabel('Публичный код в списке').fill('123-45');
  await page.getByRole('button', { name: 'Найти запись', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Начать гостевую сессию' })).toBeVisible();
  expect(sessions).toBe(0);
  await page.getByRole('button', { name: 'Начать гостевую сессию' }).click();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.getByLabel('Публичный код в списке')).toHaveValue('');
  expect(lookups).toBe(1); expect(sessions).toBe(1);
});

test('session change cancels pending lookup and clears public code without reloading public groups', async ({ page }) => {
  let release = () => {}, calls = 0;
  await page.route('**/api/v1/groups?**', route => { calls++; return route.fulfill({ json: { items: [{ id: 'group', title: 'Тестовый конкурс', universityName: 'Вуз', year: 2026, sourceId: 'source', lookupAvailable: true }], total: 1, nextCursor: null } }); });
  await page.route('**/api/v1/sources/source/lookup', async route => {
    await new Promise<void>(resolve => { release = resolve; });
    await route.fulfill({ json: { found: true, group: { title: 'Тестовый конкурс', year: 2026 }, candidate: { officialRank: 7 }, confirmationToken: 'old-token', expiresAt: '2030-01-01T00:00:00Z' } }).catch(() => {});
  });
  await page.goto('/app/watchlist/add');
  await page.getByRole('button', { name: 'Выбрать', exact: true }).click();
  await page.getByLabel('Публичный код в списке').fill('123-45');
  const sent = page.waitForRequest('**/api/v1/sources/source/lookup');
  await page.getByRole('button', { name: 'Найти запись', exact: true }).click(); await sent;
  await page.evaluate(() => dispatchEvent(new StorageEvent('storage', { key: 'admitflow-session-change' })));
  release();
  await expect(page.getByLabel('Публичный код в списке')).toHaveValue('');
  await expect(page.getByRole('button', { name: 'Найти запись', exact: true })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Подтвердить и сохранить' })).toHaveCount(0);
  expect(calls).toBe(1);
});

test('catalog rejects response from a different campaign', async ({ page }) => {
  await page.route('**/api/v1/catalog/programs?**', async route => {
    const response = await route.fetch({ url: new URL('/api/v1/catalog/programs?year=2026', route.request().url()).href });
    await route.fulfill({ response });
  });
  await page.goto('/programs?year=2027');
  await expect(page.getByRole('alert')).toContainText('Не удалось проверить');
  await expect(page.locator('.af-program-card')).toHaveCount(0);
});

test('two tabs share expiry without a request loop and restart only after explicit action', async ({ page, context }) => {
  let authorized = true, reads = 0, starts = 0;
  await context.route('**/api/v1/subscriptions', route => {
    reads++;
    return route.fulfill(authorized ? { json: [record] } : { status: 401, json: {} });
  });
  await context.route('**/api/v1/session', route => { starts++; authorized = true; return route.fulfill({ status: 204 }); });
  const second = await context.newPage();
  await page.goto('/app/watchlist'); await second.goto('/app/watchlist');
  for (const tab of [page, second]) await expect(tab.getByText('Проверенный вуз')).toBeVisible();
  expect(reads).toBe(2);
  authorized = false;
  await page.getByRole('button', { name: 'Обновить', exact: true }).click();
  for (const tab of [page, second]) {
    await expect(tab.getByRole('button', { name: 'Начать гостевую сессию' })).toBeVisible();
    await expect(tab.getByText('Проверенный вуз')).toHaveCount(0);
  }
  expect(reads).toBe(3); expect(starts).toBe(0);
  await page.getByRole('button', { name: 'Начать гостевую сессию' }).click();
  for (const tab of [page, second]) await expect(tab.getByText('Проверенный вуз')).toBeVisible();
  expect(reads).toBe(5); expect(starts).toBe(1);
  await second.close();
});

for (const status of [403, 404, 410]) test(`authoritative refresh ${status} clears previous private records`, async ({ page }) => {
  let code = 200;
  await page.route('**/api/v1/subscriptions', route => route.fulfill(code === 200 ? { json: [record] } : { status: code, json: {} }));
  await page.goto('/app/watchlist');
  await expect(page.getByText('Проверенный вуз')).toBeVisible();
  code = status;
  await page.getByRole('button', { name: 'Обновить', exact: true }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByText('Проверенный вуз')).toHaveCount(0);
});

test('public catalog 401 retries its GET without suggesting a guest session', async ({ page }) => {
  let fail = true, starts = 0;
  await page.route('**/api/v1/session', route => { starts++; return route.fulfill({ status: 204 }); });
  await page.route('**/api/v1/catalog/universities?**', route => fail ? route.fulfill({ status: 401, json: {} }) : route.continue());
  await page.goto('/universities');
  await expect(page.getByRole('alert')).toContainText('Не удалось получить доступ к данным');
  await expect(page.getByRole('button', { name: 'Начать гостевую сессию' })).toHaveCount(0);
  fail = false;
  await page.getByRole('button', { name: 'Повторить', exact: true }).click();
  await expect(page.locator('.af-program-card')).toHaveCount(12);
  expect(starts).toBe(0);
});

test('notifications preserve acknowledged state and let the user retry a failed write', async ({ page }) => {
  const createdAt = '2026-11-03T10:00:00Z';
  const event = {
    id: '00000000-0000-4000-8000-000000000001', objectType: 'program', objectId: 'published-program',
    objectTitle: 'Проверенная программа', eventType: 'snapshot_added', createdAt, source: 'official',
    before: {}, after: {}, provenance: { kind: 'admissions', url: null, checkedAt: createdAt, sha256: null },
  };
  let readAt: string | null = null;
  let writes = 0;
  await page.route('**/api/v1/auth/session', route => route.fulfill({ json: {
    account: { id: 'owner-a', email: 'owner-a@example.org', emailVerified: true },
    accessExpiresAt: '2030-01-01T10:00:00Z', absoluteExpiresAt: '2030-01-02T10:00:00Z',
  } }));
  await page.route('**/api/v1/account/profile', route => route.fulfill({ json: {
    displayName: null, city: null, targetYear: null, exams: [],
    preferences: { theme: 'system', notifications: false, notificationRefresh: 'manual' },
    consents: { personalData: false, notifications: false }, updatedAt: null,
  } }));
  const token = 'c'.repeat(43);
  await page.route('**/api/v1/auth/csrf', route => route.fulfill({ json: { csrfToken: token } }));
  await page.route('**/api/v1/account/notification-subscriptions', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/account/notifications/unread-count', route =>
    route.fulfill({ json: { unreadCount: readAt ? 0 : 1 } }));
  await page.route(/\/api\/v1\/account\/notifications(?:\?.*)?$/, route => {
    const unreadOnly = new URL(route.request().url()).searchParams.get('unread') === '1';
    return route.fulfill({ json: {
      items: unreadOnly && readAt ? [] : [{ ...event, readAt }], nextCursor: null,
    } });
  });
  await page.route(`**/api/v1/account/notifications/${event.id}/read`, route => {
    expect(route.request().method()).toBe('POST');
    expect(route.request().headers()['x-csrf-token']).toBe(token);
    if (++writes === 1) return route.abort('failed');
    readAt = '2026-11-03T11:00:00Z';
    return route.fulfill({ status: 204 });
  });

  await page.goto('/app/notifications');
  const mark = page.getByRole('button', { name: 'Отметить прочитанным' });
  const card = page.locator('.af-notice-card');
  await mark.click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(card.getByText('Непрочитано', { exact: true })).toBeVisible();
  await expect(page.getByText('Всего непрочитанных 1')).toBeVisible();
  await mark.click();
  await expect(page.getByRole('status').filter({ hasText: 'Уведомление прочитано' })).toBeVisible();
  await expect(mark).toHaveCount(0);
  await expect(page.getByText('Всего непрочитанных 0')).toBeVisible();
  await page.reload();
  await expect(card.getByText(event.objectTitle, { exact: true })).toBeVisible();
  await expect(mark).toHaveCount(0);
  await page.getByRole('checkbox', { name: 'Только непрочитанные' }).check();
  await page.getByRole('button', { name: 'Применить фильтры' }).click();
  await expect(page.getByText('Уведомлений пока нет')).toBeVisible();
  expect(writes).toBe(2);
});

test('position history compares dated positions within one saved competition', async ({ page }) => {
  await page.route('**/api/v1/subscriptions', route => route.fulfill({ json: [{
    id: 'my-subscription', createdAt: '2026-07-01T10:00:00Z',
    group: { id: 'g1', title: 'Информатика', universityName: 'Вуз', year: 2026,
      seats: 17, sourceUrl: null, dataKind: 'archive' },
  }] }));
  await page.route('**/api/v1/subscriptions/my-subscription/history?**', route => route.fulfill({ json: {
    items: [{ id: 'newer', fetchedAt: '2026-07-04T10:00:00Z', officialRank: 12 },
      { id: 'older', fetchedAt: '2026-07-03T10:00:00Z', officialRank: 16 }]
      .map(item => ({ id: item.id, present: true, candidate: { officialRank: item.officialRank,
          score: item.id === 'newer' ? '190.00' : '186.00', consent: null, participation: 'unknown' },
        group: { id: 'g1', sourceId: 'source', fetchedAt: item.fetchedAt, dataKind: 'archive',
          seats: item.id === 'newer' ? 17 : 16 },
        modelVersion: item.id === 'newer' ? 'source-facts-v1' : 'source-confirmation-v1' })),
    nextCursor: null,
  } }));
  await page.goto('/app/history');
  await expect(page.getByText('Место 12 · выше на 4')).toBeVisible();
  await expect(page.getByText('Место 16', { exact: true })).toBeVisible();
  await expect(page.getByText('Число мест: 16 → 17 · Баллы: 186 → 190')).toBeVisible();
});

test('contest score comparison covers the full snapshot, ties and participation filters', async ({ page }) => {
  const snapshot = { ...competitionInfo.snapshot, seats: 2, rowCount: 120 };
  await page.route('**/api/v1/competitions/g1', route => route.fulfill({ json: { ...competitionInfo, snapshot } }));
  await page.route('**/api/v1/competitions/g1/summary', route => route.fulfill({ json: {
    snapshotId: snapshot.id, total: 120, seats: 2, byConsent: { yes: 3, no: 117, unknown: 0 },
    byParticipation: { active: 118, enrolled: 2, withdrawn: 0, unknown: 0 }, scoreKnown: 120, scoreBins: [],
    priorityFirst: 0, priorityKnown: 0, myRank: null, aboveMe: null, warnings: [], activeConsent: 1,
    enrolledMinimum: '260', scoreDistribution: [{ score: '300', count: 60, consent: 1 }, { score: '260', count: 60, consent: 2 }],
  } }));
  await page.route('**/api/v1/competitions/g1/rows?**', route =>
    route.fulfill({ json: { items: [competitionRow(1)], total: 120, nextOffset: 50 } }));
  await page.goto('/app/competitions/g1');
  const input = page.getByLabel('Сумма баллов');
  for (const [score, expected] of [['310', '1'], ['260', '61–121'], ['280,5', '61'], ['190', '121']]) {
    await input.fill(score);
    await page.getByRole('button', { name: 'Показать место' }).click();
    await expect(page.locator('.af-score-result strong')).toHaveText('По баллам: ' + expected + ' место');
  }
  await expect(page.locator('.af-boundary b')).toHaveText(['300', '260']);
  const filtered = page.waitForRequest(req => req.url().includes('/rows?') && req.url().includes('participation=enrolled'));
  await page.getByLabel('Участие', { exact: true }).selectOption('enrolled');
  await filtered;
  await expect(page).toHaveURL(/participation=enrolled/);
  await page.reload();
  await expect(page.getByLabel('Участие', { exact: true })).toHaveValue('enrolled');
});


test('imported competition retains history while hiding its external provider', async ({ page }) => {
  const imported = { ...competitionInfo, snapshot: {
    ...competitionInfo.snapshot, sourceUrl: 'https://www.postupashkin.ru/catalog/rtu-mirea/priem-2026/list/75422',
  } };
  await page.route('**/api/v1/competitions/g1', route => route.fulfill({ json: imported }));
  await page.route('**/api/v1/competitions/g1/rows?**', route =>
    route.fulfill({ json: { items: [competitionRow(1)], total: 1, nextOffset: null } }));
  await page.goto('/app/competitions/g1');
  await expect(page.getByRole('heading', { name: 'Источник и обновления' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Таблица конкурсного списка' })).toBeVisible();
  await expect(page.getByText('Снимок получен', { exact: false })).toBeVisible();
  await expect(page.locator('a[href*="postupashkin.ru"]')).toHaveCount(0);
  await expect(page.getByText(/поступашкин/i)).toHaveCount(0);
});
