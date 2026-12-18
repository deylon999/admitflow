import { expect, test, type Page } from '@playwright/test';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { clock, login, register } from './auth-live-support';
import favoritePrograms from '../../shared/favorites-reviewed.json' with { type: 'json' };

test.use({ trace: 'off', screenshot: 'off', video: 'off' });
test.afterEach(() => { clock(0); });
const center = '/app/notifications';
const api = '/api/v1';
const accountFeed = api + '/account/notifications';
const headers = { 'X-Requested-With': 'abiturient', Origin: 'http://127.0.0.1:5301' };
const cards = (page: Page) => page.locator('.af-notice-card');
const localKey = 'admitflow-notification-read-v1';

test('unsubscribe confirmation retries temporary errors under its Content Security Policy', async ({ page }) => {
    const confirmationPath = '/api/notification-unsubscribe';
    const submitPath = '**/api/v1/notification-unsubscribe';
    let attempts = 0;
    await page.route(submitPath, async route => {
        attempts += 1;
        if (attempts === 1) return route.abort();
        if (attempts === 2) {
            return route.fulfill({ status: 503, headers: { 'Retry-After': '1' }, json: { code: 'account_busy' } });
        }
        return route.fulfill({ status: 204 });
    });

    const confirmation = await page.goto(confirmationPath + '#token=retry-fixture');
    const script = await page.locator('script').textContent();
    expect(script).not.toBeNull();
    const hash = createHash('sha256').update(script ?? '').digest('base64');
    expect(confirmation?.headers()['content-security-policy']).toContain("script-src 'sha256-" + hash + "'");

    const button = page.getByRole('button', { name: 'Отключить email-уведомления' });
    const status = page.getByRole('status');
    await button.click();
    await expect(status).toHaveText('Не удалось отключить уведомления. Повторите попытку.');
    await expect(button).toBeEnabled();
    await button.click();
    await expect(status).toHaveText('Повторите через секунду.');
    await expect(button).toBeEnabled();
    await button.click();
    await expect(status).toHaveText('Email-уведомления отключены.');
    await expect(button).toBeDisabled();

    await page.unroute(submitPath);
    await page.goto('about:blank');
    await page.goto(confirmationPath + '#token=invalid');
    const invalidResponse = page.waitForResponse(response => new URL(response.url()).pathname === api + '/notification-unsubscribe');
    await button.click();
    expect((await invalidResponse).status()).toBe(404);
    await expect(status).toHaveText('Ссылка недоступна или срок её действия истёк.');
    await expect(button).toBeDisabled();
});

async function publish(value: '4' | '5' | 'guest' | 'program-initial' | 'program-next' | 'guest-history' | 'broken-import') {
    const directory = process.env.AUTH_TEST_DIRECTORY!;
    const command = join(directory, 'notification-publish.txt');
    const receipt = join(directory, 'notification-receipt.json');
    rmSync(receipt, { force: true });
    writeFileSync(command + '.next', value);
    renameSync(command + '.next', command);
    await expect.poll(() => existsSync(receipt)).toBe(true);
    const result = JSON.parse(readFileSync(receipt, 'utf8'));
    expect(result.command).toBe(value);
    if (!result.ok) throw new Error(result.traceback);
}

async function csrf(page: Page) {
    const result = await page.request.get(api + '/auth/csrf', { headers });
    expect(result.status()).toBe(200);
    return { ...headers, 'X-CSRF-Token': (await result.json()).csrfToken };
}
async function guest(page: Page, code?: string) {
    expect((await page.request.post(api + '/session', { headers })).status()).toBe(204);
    if (!code) return;
    const lookup = await page.request.post(api + '/sources/sgu-2026-4588/lookup', { headers, data: { publicCode: code } });
    expect(lookup.status()).toBe(200);
    const found = await lookup.json();
    expect(found.found).toBe(true);
    expect((await page.request.post(api + '/subscriptions', { headers, data: { confirmationToken: found.confirmationToken } })).status()).toBe(201);
}

test('PostgreSQL notifications: publication, filters, read state, second device, settings and account isolation', async ({ page, browser, baseURL }, info) => {
    test.setTimeout(120_000);
    info.annotations.push({ type: 'browser-engine', description: browser.browserType().name() });
    clock(4 * 86400);
    const first = 'notification-primary@example.org', second = 'notification-secondary@example.org';
    await register(page, first);
    await login(page, first);
    const program = favoritePrograms[0];
    await page.goto('/programs/' + program.id);
    await page.getByRole('button', { name: 'В избранное: ' + program.title, exact: true }).click();
    expect(await (await page.request.get(api + '/account/notification-subscriptions')).json()).toEqual([]);
    await page.goto('/app/competitions/group-1');
    await page.getByRole('button', { name: 'Подписаться на уведомления' }).click();
    await expect(page.getByRole('button', { name: 'Отключить уведомления' })).toBeVisible();

    await page.goto(center);
    await expect(page.getByRole('heading', { name: 'Уведомлений пока нет' })).toBeVisible();
    await publish('4');
    await publish('5');
    await page.reload();
    await expect(cards(page)).toHaveCount(2);
    await expect(page.getByText('Всего непрочитанных 2', { exact: true })).toBeVisible();
    const recorded = (await (await page.request.get(accountFeed)).json()).items;
    expect(recorded).toHaveLength(2);
    const utcDate = recorded[0].createdAt.slice(0, 10);

    const types = page.getByLabel('Тип события');
    for (const type of ['rank_changed', 'score_changed', 'consent_changed']) {
        await expect(types.locator('option[value=' + type + ']')).toHaveCount(0);
    }
    await types.selectOption('snapshot_added');
    await page.getByLabel('Тип объекта').selectOption('competition_group');
    const objects = page.getByRole('combobox', { name: 'Объект', exact: true });
    await expect(objects.getByRole('option', { name: 'Synthetic group' })).toBeAttached();
    await objects.selectOption('competition_group:group-1');
    await page.getByLabel('С даты UTC').fill('2000-01-01');
    await page.getByLabel('По дату UTC').fill('2000-01-02');
    await page.getByRole('button', { name: 'Применить фильтры' }).click();
    await expect(page.getByRole('heading', { name: 'Уведомлений пока нет' })).toBeVisible();
    await expect(page.getByText('Всего непрочитанных 2', { exact: true })).toBeVisible();
    await page.getByLabel('По дату UTC').fill(utcDate);
    await page.getByRole('button', { name: 'Применить фильтры' }).click();
    await expect(cards(page)).toHaveCount(2);
    const filtered = new URL(page.url());
    expect(filtered.searchParams.get('objectId')).toBe('group-1');
    expect(filtered.searchParams.get('eventType')).toBe('snapshot_added');
    expect([...filtered.searchParams.keys()].sort()).toEqual(['createdFrom', 'createdThrough', 'eventType', 'objectId', 'objectType']);
    await page.evaluate(() => history.back());
    await expect(page.getByRole('heading', { name: 'Уведомлений пока нет' })).toBeVisible();
    await page.evaluate(() => history.forward());
    await expect(cards(page)).toHaveCount(2);
    await expect(cards(page).first().getByRole('link', { name: 'Synthetic group' })).toHaveAttribute('href', '/app/competitions/group-1');

    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    const mark = cards(page).first().getByRole('button', { name: 'Отметить прочитанным' });
    await mark.focus();
    await page.keyboard.press('Space');
    await expect(page.getByText('Всего непрочитанных 1', { exact: true })).toBeVisible();
    await page.reload();
    await expect(cards(page).first().getByText('Непрочитано')).toHaveCount(0);

    const otherDevice = await browser.newContext({ baseURL });
    try {
        const secondPage = await otherDevice.newPage();
        await login(secondPage, first);
        await secondPage.goto(center);
        await expect(secondPage.getByText('Всего непрочитанных 1', { exact: true })).toBeVisible();
        await secondPage.getByRole('button', { name: 'Отметить все прочитанными' }).click();
        await expect(secondPage.getByText('Всего непрочитанных 0', { exact: true })).toBeVisible();
    } finally { await otherDevice.close(); }

    await page.goto('/app');
    const summary = page.locator('.af-notice-summary');
    await expect(summary.getByText('Всего непрочитанных 0', { exact: true })).toBeVisible();
    await expect(summary.getByRole('listitem')).toHaveCount(2);
    await page.route(/\/api\/v1\/account\/notifications\?/, route => route.abort());
    await summary.getByRole('link', { name: 'Центр уведомлений ↗' }).click();
    await expect(page.getByRole('alert').getByRole('heading', { name: 'Не удалось загрузить данные' })).toBeVisible();
    await page.unroute(/\/api\/v1\/account\/notifications\?/);
    await page.getByRole('alert').getByRole('button', { name: 'Повторить' }).click();
    await expect(cards(page)).toHaveCount(2);

    await page.goto('/app/settings');
    const email = page.getByLabel('Частота email');
    await expect(email.locator('option[value=weekly]')).toHaveJSProperty('disabled', true);
    await expect(email.locator('option[value=daily]')).toHaveJSProperty('disabled', true);
    expect((await page.request.put(api + '/account/notification-preferences', { headers: await csrf(page),
        data: { emailEnabled: true, frequency: 'daily' } })).status()).toBe(422);
    const consent = await page.request.put(api + '/account/profile', { headers: await csrf(page),
        data: { consents: { notifications: true } } });
    expect(consent.status()).toBe(200);
    for (const frequency of ['daily', 'instant']) {
        const response = await page.request.put(api + '/account/notification-preferences', { headers: await csrf(page),
            data: { emailEnabled: true, frequency } });
        expect(response.status()).toBe(422);
        expect((await response.json()).code).toBe('smtp_unavailable');
    }
    const savedPreferences = await page.request.get(api + '/account/notification-preferences');
    expect(await savedPreferences.json()).toMatchObject({
        smtpConfigured: false, notificationConsent: true, emailEnabled: false, frequency: 'off',
    });
    await page.reload();
    await expect(email.locator('option[value=daily]')).toHaveJSProperty('disabled', true);
    await expect(email.locator('option[value=instant]')).toHaveJSProperty('disabled', true);
    await expect(page.getByText('Почтовый сервис сейчас недоступен.')).toBeVisible();
    // Simulate stale configuration from a prior deployment. The PUT goes to the real API.
    let stale = true;
    await page.route('**/api/v1/account/notification-preferences', async route => {
        if (route.request().method() !== 'GET' || !stale) return route.continue();
        stale = false;
        const response = await route.fetch();
        await route.fulfill({ response, json: { ...await response.json(), smtpConfigured: true } });
    });
    await page.reload();
    await expect(email.locator('option[value=daily]')).toHaveJSProperty('disabled', false);
    await email.selectOption('daily');
    const save = page.getByRole('button', { name: 'Сохранить параметры уведомлений' });
    await save.click();
    await expect(page.getByText('Почтовый сервис для уведомлений сейчас недоступен.')).toBeVisible();
    await expect(page.getByText('Параметры уведомлений сохранены.')).toHaveCount(0);
    await expect(email.locator('option[value=daily]')).toHaveJSProperty('disabled', true);
    await expect(save).toBeDisabled();
    await email.selectOption('off');
    await expect(save).toBeEnabled();
    await page.unroute('**/api/v1/account/notification-preferences');
    const settings = page.getByRole('group', { name: 'В приложении' });
    for (const selection of await settings.getByRole('checkbox').all()) {
        if (await selection.isChecked()) await selection.uncheck();
    }
    await expect(settings.getByText('Типы не выбраны.', { exact: false })).toBeVisible();
    await page.getByRole('button', { name: 'Сохранить параметры уведомлений' }).click();
    await expect(page.getByText('Параметры уведомлений сохранены.')).toBeVisible();
    await page.goto(center);
    await expect(page.getByRole('heading', { name: 'Уведомлений пока нет' })).toBeVisible();
    await page.goto('/app/settings');
    await page.getByRole('button', { name: 'Сбросить параметры уведомлений' }).click();
    await expect(page.getByText('Параметры уведомлений сброшены.')).toBeVisible();
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(page).toHaveURL(/\/auth\/login/);
    await page.goto(center);
    await expect(cards(page)).toHaveCount(0);
    await register(page, second);
    await login(page, second);
    await page.goto(center);
    await expect(page.getByRole('heading', { name: 'Уведомлений пока нет' })).toBeVisible();
    const foreign = await page.request.post(accountFeed + '/' + recorded[0].id + '/read', { headers: await csrf(page) });
    expect(foreign.status()).toBe(404);
    await page.goto('/app/settings');
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await login(page, first);
    await page.goto(center);
    await expect(page.getByText('Всего непрочитанных 0', { exact: true })).toBeVisible();
    await expect(cards(page)).toHaveCount(2);
    await page.getByRole('button', { name: 'Очистить историю' }).click();
    await page.getByRole('button', { name: 'Подтвердить очистку' }).click();
    await expect(page.getByRole('heading', { name: 'Уведомлений пока нет' })).toBeVisible();

    await publish('program-initial');
    const result = await page.request.get(api + '/catalog/programs?q=Example%20Fashion');
    expect(result.status()).toBe(200);
    const publicProgram = (await result.json()).items[0];
    const programUrl = '/programs/' + publicProgram.id;
    await page.goto(programUrl);
    await page.getByRole('button', { name: 'Подписаться на уведомления' }).click();
    await expect(page.getByRole('button', { name: 'Отключить уведомления' })).toBeVisible();
    await publish('program-next');
    await page.goto(center);
    await expect(cards(page)).toHaveCount(1);
    const publishedLink = cards(page).getByRole('link', { name: 'Reviewed updated title' });
    await expect(publishedLink).toHaveAttribute('href', programUrl);
    await publishedLink.click();
    await expect(page.getByRole('heading', { name: 'Reviewed updated title', exact: true })).toBeVisible();
});

test('PostgreSQL notifications: private guest events, separate local state and changed guest session', async ({ page, browser, baseURL }, info) => {
    test.setTimeout(60_000);
    clock(0);
    info.annotations.push({ type: 'browser-engine', description: browser.browserType().name() });
    const isolated = await browser.newContext({ baseURL });
    try {
        const secondPage = await isolated.newPage();
        await guest(page, 'FIXTURE-000001');
        await guest(secondPage, 'FIXTURE-000002');
        await publish('guest');
        await page.goto(center);
        const privateEvent = cards(page).filter({ hasText: 'Изменилось конкурсное согласие' });
        await expect(privateEvent).toHaveCount(1);
        await privateEvent.getByRole('button', { name: 'Отметить прочитанным' }).click();
        await page.reload();
        await expect(privateEvent).toBeVisible();
        await expect(privateEvent.getByText('Непрочитано')).toHaveCount(0);
        const stored = JSON.parse((await page.evaluate(key => localStorage.getItem(key), localKey))!);
        expect(Object.keys(stored).sort()).toEqual(['read', 'scope']);
        expect(stored.scope).toMatch(/^[a-f0-9]{64}$/);
        expect(stored.read).toHaveLength(1);
        expect(stored.read[0]).toMatch(/^[a-f0-9-]{36}$/);
        await page.getByLabel('Только непрочитанные').check();
        await page.getByRole('button', { name: 'Применить фильтры' }).click();
        await expect(privateEvent).toHaveCount(0);
        await secondPage.goto(center);
        await expect(cards(secondPage).filter({ hasText: 'Изменилось конкурсное согласие' })).toHaveCount(0);
        await expect(cards(secondPage)).toHaveCount(1);
        expect(await secondPage.evaluate(key => localStorage.getItem(key), localKey)).toBeNull();

        expect((await page.request.delete(api + '/session', { headers })).status()).toBe(204);
        await guest(page);
        await page.goto(center);
        await expect(page.getByRole('heading', { name: 'Уведомлений пока нет' })).toBeVisible();
        await expect(cards(page)).toHaveCount(0);
    } finally { await isolated.close(); }
});


test('PostgreSQL guest history: exact count, bounded pages, stored read state and failure recovery', async ({ page }) => {
    test.setTimeout(60_000);
    await guest(page, 'FIXTURE-000001');
    await publish('guest-history');
    const requests: URL[] = [];
    const cardRequests: string[] = [];
    page.on('request', request => {
        const url = new URL(request.url());
        if (url.pathname === api + '/notifications/query') requests.push(url);
        if (/^\/api\/v1\/(catalog\/programs|competitions)\/[^/]+$/.test(url.pathname)) cardRequests.push(url.pathname);
    });
    await page.goto('/app');
    const summary = page.locator('.af-notice-summary');
    await expect(summary.getByText('Всего непрочитанных 75', { exact: true })).toBeVisible();
    await expect(summary.getByRole('listitem')).toHaveCount(3);
    expect(requests.length).toBeGreaterThan(0);
    expect(requests.every(url => url.search === '?limit=3')).toBe(true);

    requests.length = 0;
    await summary.getByRole('link', { name: 'Центр уведомлений ↗' }).click();
    await expect(cards(page)).toHaveCount(20);
    await expect(page.getByText('Всего непрочитанных 75', { exact: true })).toBeVisible();
    expect(requests.every(url => !url.searchParams.has('before'))).toBe(true);
    for (const type of ['rank_changed', 'score_changed', 'consent_changed']) {
        await expect(page.getByLabel('Тип события').locator('option[value=' + type + ']')).toHaveCount(1);
    }
    expect(cardRequests).toEqual([]);
    await page.getByRole('button', { name: 'Следующая страница' }).click();
    await expect(cards(page).first().getByText('Число записей · 54')).toBeVisible();
    await cards(page).first().getByRole('button', { name: 'Отметить прочитанным' }).click();
    await expect(page.getByText('Всего непрочитанных 74', { exact: true })).toBeVisible();

    await page.route(/\/api\/v1\/notifications\/query/, route => route.abort());
    await page.reload();
    await expect(page.getByRole('alert').getByRole('heading', { name: 'Не удалось загрузить данные' })).toBeVisible();
    await expect(page.getByText('Всего непрочитанных 0', { exact: true })).toHaveCount(0);
    await page.unroute(/\/api\/v1\/notifications\/query/);
    await page.getByRole('alert').getByRole('button', { name: 'Повторить' }).click();
    await expect(page.getByText('Всего непрочитанных 74', { exact: true })).toBeVisible();
    await page.getByLabel('Только непрочитанные').check();
    await page.getByRole('button', { name: 'Применить фильтры' }).click();
    await page.getByRole('button', { name: 'Следующая страница' }).click();
    await expect(cards(page).first().getByText('Число записей · 53')).toBeVisible();

    await page.getByRole('button', { name: 'Отметить все прочитанными' }).click();
    await expect(page.getByText('Всего непрочитанных 0', { exact: true })).toBeVisible();
    await expect(cards(page)).toHaveCount(0);
    await page.goto('/app');
    await expect(summary.getByText('Всего непрочитанных 0', { exact: true })).toBeVisible();
    await expect(summary.getByRole('listitem')).toHaveCount(3);
});

test('PostgreSQL publication fixture surfaces the actual rejection and traceback', async () => {
    await expect(publish('broken-import')).rejects.toThrow(/Traceback[\s\S]*Program publication rejected: validation\/(?:catalog_)?original_hash_mismatch/);
});


test('account dashboard refreshes unread counts using the saved in-app interval', async ({ page }) => {
    // Use a fresh hourly registration bucket; earlier live tests exhaust the baseline window.
    clock(7 * 86400);
    const email = 'notification-refresh@example.org';
    await register(page, email);
    await login(page, email);
    await page.goto('/app/settings');
    const refresh = page.getByLabel('ОБНОВЛЕНИЕ ЦЕНТРА УВЕДОМЛЕНИЙ');
    await refresh.selectOption('minute');
    await page.getByRole('button', { name: 'Сохранить настройки' }).click();
    await expect(page.getByRole('status')).toContainText('Настройки сохранены на сервере.');
    await page.reload();
    await expect(refresh).toHaveValue('minute');

    await page.clock.install();
    const [profile] = await Promise.all([
        page.waitForResponse(response => response.url().endsWith('/api/v1/account/profile') && response.ok()),
        page.goto('/app'),
    ]);
    expect((await profile.json()).preferences.notificationRefresh).toBe('minute');
    await expect(page.locator('.af-notice-summary').getByText(/Всего непрочитанных/)).toBeVisible();
    const refreshed = page.waitForResponse(response => response.url().endsWith('/api/v1/account/notifications/unread-count') && response.ok());
    await page.clock.fastForward(61_000);
    await refreshed;
});
