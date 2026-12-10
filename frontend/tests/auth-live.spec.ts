import { expect, test, type Page } from '@playwright/test';
import { readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
// Test credentials never enter trace/video/screenshots or published reports.
test.use({ trace: 'off', screenshot: 'off', video: 'off' });
test.describe.configure({ mode: 'serial' });
test.beforeEach(({ browser, browserName }, info) => {
    expect(browser.browserType().name()).toBe(browserName);
    info.annotations.push({ type: 'browser-engine', description: browserName });
});
const password = 'a safe isolated original phrase';
const replacement = 'a different isolated new phrase';
function clock(seconds: number) {
    const file = join(process.env.AUTH_TEST_DIRECTORY!, 'clock.json');
    writeFileSync(file + '.next', String(seconds)); renameSync(file + '.next', file);
}
function token(email: string, purpose: string): string {
    const rows: { email: string; purpose: string; token: string | null }[] = readFileSync(join(process.env.AUTH_TEST_DIRECTORY!, 'mailbox.jsonl'), 'utf8').trim().split('\n').filter(Boolean).map(line => JSON.parse(line));
    const found = rows.filter(row => row.email === email && row.purpose === purpose && row.token).at(-1);
    if (!found?.token) throw Error('Expected test mail was not delivered.');
    return found.token;
}
async function openEmailAction(page: Page, purpose: 'verify' | 'reset', value: string) {
    try { await page.goto(`/auth/${purpose}#token=${value}`); }
    catch { throw Error('Email action navigation failed.'); }
}
async function login(page: Page, email: string, secret = password) {
    await page.goto('/auth/login');
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(secret);
    await page.getByRole('button', { name: 'Войти ↗', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Мой аккаунт', exact: true })).toBeVisible();
}
async function register(page: Page, email: string) {
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(password);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(password);
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    await openEmailAction(page, 'verify', token(email, 'verify'));
    await expect.poll(() => new URL(page.url()).hash.length).toBe(0);
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Теперь можно войти');
}

test('PostgreSQL dispatch receipt drives UI resend; replaced verification link is unusable', async ({ page }) => {
    clock(0);
    const email = 'pg-resend-contract@example.org';
    await page.clock.install();
    await page.goto('/auth/register');
    const resend = page.getByRole('button', { name: 'Отправить письмо повторно', exact: true });
    await expect(resend).toHaveCount(0);
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(password);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(password);
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Почтовый сервер принял письмо');
    const original = token(email, 'verify');
    await expect(resend).toBeDisabled();
    clock(61);
    await page.clock.fastForward(61000);
    await expect(resend).toBeEnabled();
    const [response] = await Promise.all([
        page.waitForResponse(res => res.url().endsWith('/auth/verification/request') && res.request().method() === 'POST'),
        resend.click(),
    ]);
    expect(response.status()).toBe(202);
    expect((await response.json()).dispatch).toBe('accepted');
    await expect(page.getByRole('status')).toContainText('Почтовый сервер принял письмо');
    const replacementToken = token(email, 'verify');
    expect(replacementToken === original).toBe(false);
    await openEmailAction(page, 'verify', original);
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
    await openEmailAction(page, 'verify', replacementToken);
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Теперь можно войти');
    await login(page, email);
});
test('PostgreSQL account lifecycle, strict refresh across tabs, guest preservation and recovery revocation', async ({ page, context }) => {
    test.setTimeout(90000); clock(0);
    const email = 'pg-browser@example.org';
    await page.goto('/app');
    await Promise.all([
        page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/session' && response.request().method() === 'POST' && response.status() === 204),
        page.getByRole('button', { name: 'Начать гостевую сессию' }).click(),
    ]);
    await expect.poll(async () => (await context.cookies()).some(cookie => cookie.name === 'abiturient_session')).toBe(true);
    const guest = (await context.cookies()).find(cookie => cookie.name === 'abiturient_session');
    if (!guest) throw Error('Guest cookie missing.');
    await register(page, email);
    await login(page, email);
    const oldCookies = (await context.cookies()).filter(cookie => cookie.name.startsWith('admitflow_'));
    await page.reload(); await expect(page.locator('#root')).toContainText(email);
    const other = await context.newPage(); await other.goto('/app/profile');
    await expect(other.locator('#root')).toContainText(email);
    let rotations = 0;
    context.on('request', req => { if (req.url().endsWith('/auth/refresh') && req.method() === 'POST') rotations++; });
    clock(901);
    await Promise.all([page.reload(), other.reload()]);
    await expect(page.locator('#root')).toContainText(email); await expect(other.locator('#root')).toContainText(email);
    expect(rotations).toBe(1);
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(other.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await expect(other).toHaveURL(/\/auth\/login\?next=%2Fapp%2Fprofile$/);
    expect((await context.cookies()).find(cookie => cookie.name === 'abiturient_session')?.value === guest.value).toBe(true);
    // Replaying old credentials must fail against the real backend.
    const replay = await context.browser()!.newContext();
    await replay.addCookies(oldCookies);
    const denied = await replay.request.get('http://127.0.0.1:5301/api/v1/auth/session', { headers: { 'X-Requested-With': 'abiturient' } });
    expect(denied.status()).toBe(401); await replay.close();
    await login(page, email);
    const activeCookies = (await context.cookies()).filter(cookie => cookie.name.startsWith('admitflow_'));
    await page.goto('/auth/recovery'); await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByRole('button', { name: 'Получить инструкцию ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    const reset = token(email, 'reset');
    await openEmailAction(page, 'reset', reset);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(replacement);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(replacement);
    await page.getByRole('button', { name: 'Сохранить пароль ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Войдите с новым паролем');
    await expect(other.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    const revoked = await context.browser()!.newContext(); await revoked.addCookies(activeCookies);
    expect((await revoked.request.get('http://127.0.0.1:5301/api/v1/auth/session', { headers: { 'X-Requested-With': 'abiturient' } })).status()).toBe(401); await revoked.close();
    await login(page, email, replacement);
    await openEmailAction(page, 'reset', reset);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(password);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(password);
    await page.getByRole('button', { name: 'Сохранить пароль ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
    await page.goto('/app');
    await expect(page.getByRole('button', { name: 'Начать гостевую сессию' })).toHaveCount(0);
    expect((await context.cookies()).find(cookie => cookie.name === 'abiturient_session')?.value === guest.value).toBe(true);
    clock(31 * 86400);
    await other.reload(); await expect(other.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    clock(0);
});

test('PostgreSQL profile CRUD, EGE scores, settings, privacy consent and owner isolation', async ({ page, context }) => {
    test.setTimeout(150000); clock(0);
    const email = 'profile-owner@example.org', otherEmail = 'profile-other@example.org';
    await register(page, email);
    await login(page, email);
    await expect(page.getByRole('heading', { name: 'Мой аккаунт', exact: true })).toBeVisible();

    await page.getByLabel('ИМЯ', { exact: true }).fill('Анна Тестова');
    await page.getByLabel('ГОРОД', { exact: true }).fill('Москва');
    await page.getByLabel('ГОД ПОСТУПЛЕНИЯ', { exact: true }).fill('2027');
    await page.getByLabel('Согласен на обработку персональных данных').check();
    await page.getByRole('button', { name: '+ Добавить предмет' }).click();
    await page.getByLabel('Балл: Русский язык').fill('88');
    await page.getByRole('button', { name: '+ Добавить предмет' }).click();
    await page.getByLabel('Балл: Математика (профильная)').fill('90');
    await page.getByRole('button', { name: 'Сохранить профиль' }).click();
    await expect(page.getByRole('status')).toContainText('Профиль сохранён на сервере');
    await page.reload();
    await expect(page.getByLabel('ИМЯ', { exact: true })).toHaveValue('Анна Тестова');
    await expect(page.getByLabel('Балл: Русский язык')).toHaveValue('88');
    await expect(page.getByLabel('Балл: Математика (профильная)')).toHaveValue('90');

    for (const [width, height] of [[320, 800], [390, 844], [768, 1024], [1440, 900]]) {
        await page.setViewportSize({ width, height });
        await expect(page.getByLabel('ИМЯ', { exact: true })).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
        await page.screenshot({ path: test.info().outputPath(`account-profile-${width}.png`), fullPage: true });
    }

    await page.goto('/app');
    await expect(page.getByRole('heading', { name: 'Мой профиль', exact: true })).toBeVisible();
    await expect(page.locator('#root')).toContainText('Анна Тестова');
    await expect(page.locator('#root')).toContainText('Баллы ЕГЭ');

    const secondDevice = await context.browser()!.newContext();
    const second = await secondDevice.newPage();
    await login(second, email);
    await expect(second.getByLabel('ИМЯ', { exact: true })).toHaveValue('Анна Тестова');
    await expect(second.getByLabel('Балл: Математика (профильная)')).toHaveValue('90');

    const otherContext = await context.browser()!.newContext();
    const other = await otherContext.newPage();
    await register(other, otherEmail);
    await login(other, otherEmail);
    await expect(other.getByLabel('ИМЯ', { exact: true })).toHaveValue('');
    await expect(other.locator('#root')).not.toContainText('Анна Тестова');

    await page.goto('/app/settings');
    await page.getByLabel('ТЕМА ИНТЕРФЕЙСА').selectOption('dark');
    await page.getByLabel('Согласен получать уведомления по email').check();
    await page.getByRole('button', { name: 'Сохранить настройки' }).click();
    await expect(page.getByRole('status')).toContainText('Настройки сохранены на сервере');
    await page.reload();
    await expect(page.getByLabel('ТЕМА ИНТЕРФЕЙСА')).toHaveValue('dark');
    await expect(page.getByLabel('Согласен получать уведомления по email')).toBeChecked();

    for (const [width, height] of [[320, 800], [390, 844], [768, 1024], [1440, 900]]) {
        await page.setViewportSize({ width, height });
        await expect(page.getByRole('button', { name: 'Сохранить настройки' })).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
        await page.screenshot({ path: test.info().outputPath(`account-settings-${width}.png`), fullPage: true });
    }

    await page.setViewportSize({ width: 320, height: 800 });
    const deleteTrigger = page.getByRole('button', { name: 'Очистить мои данные' });
    await deleteTrigger.press('Enter');
    const dialog = page.getByRole('dialog', { name: 'Удалить данные профиля?' });
    const cancel = dialog.getByRole('button', { name: 'Отмена' });
    const confirm = dialog.getByRole('button', { name: 'Удалить данные', exact: true });
    await expect(dialog).toBeVisible();
    await expect(cancel).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(confirm).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(cancel).toBeFocused();
    await page.screenshot({ path: test.info().outputPath('delete-profile-dialog-320.png') });
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(deleteTrigger).toBeFocused();
    await deleteTrigger.press('Space');
    await page.getByRole('button', { name: 'Удалить данные', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('Данные профиля, баллы и согласия удалены');
    await page.goto('/app/profile');
    await expect(page.getByLabel('ИМЯ', { exact: true })).toHaveValue('');
    await expect(page.getByText('Баллы пока не добавлены.')).toBeVisible();
    await expect(page.getByLabel('Согласен на обработку персональных данных')).not.toBeChecked();
    await expect(page.locator('#root')).not.toContainText('Анна Тестова');
    await otherContext.close(); await secondDevice.close();
});

test('PostgreSQL account switch, other-account recovery isolation, wrong password and CSRF', async ({ page, context }) => {
    clock(0);
    const alice = 'switch-alice@example.org', bob = 'switch-bob@example.org';
    await register(page, alice); await register(page, bob);
    await login(page, alice);
    const other = await context.newPage(); await other.goto('/app/profile');
    await expect(other.locator('#root')).toContainText(alice);
    await login(page, bob);
    await expect(other.locator('#root')).toContainText(bob);
    await expect(other.locator('#root')).not.toContainText(alice);
    const csrfDenied = await context.request.post('http://127.0.0.1:5301/api/v1/auth/logout', { headers: { 'X-Requested-With': 'abiturient', Origin: 'http://127.0.0.1:5301' }, data: {} });
    expect(csrfDenied.status()).toBe(403);
    await page.reload(); await expect(page.locator('#root')).toContainText(bob);
    // Resetting Alice must not revoke the browser's independent Bob session.
    await page.goto('/auth/recovery');
    await page.getByLabel('EMAIL', { exact: true }).fill(alice);
    await page.getByRole('button', { name: 'Получить инструкцию ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    await openEmailAction(page, 'reset', token(alice, 'reset'));
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(replacement);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(replacement);
    await page.getByRole('button', { name: 'Сохранить пароль ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Войдите с новым паролем');
    await expect(other.locator('#root')).toContainText(bob);
    await page.goto('/app/profile'); await expect(page.locator('#root')).toContainText(bob);
    await page.goto('/auth/login');
    await page.getByLabel('EMAIL', { exact: true }).fill(bob);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('incorrect long password');
    await page.getByRole('button', { name: 'Войти ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Не удалось войти');
});

function mailMode(value: 'available' | 'fail') {
    const file = join(process.env.AUTH_TEST_DIRECTORY!, 'mail-mode.json');
    writeFileSync(file + '.next', value); renameSync(file + '.next', file);
}
test.afterEach(() => { clock(0); mailMode('available'); });

test('PostgreSQL unverified login, resend, token purpose separation and expired verification', async ({ page, context }) => {
    const email = 'unverified-browser@example.org';
    await page.clock.install();
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(password);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(password);
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    const original = token(email, 'verify');
    const denied = await context.newPage();
    await denied.goto('/auth/login');
    await denied.getByLabel('EMAIL', { exact: true }).fill(email);
    await denied.getByLabel('ПАРОЛЬ', { exact: true }).fill(password);
    await denied.getByRole('button', { name: 'Войти ↗' }).click();
    await expect(denied.getByRole('alert')).toContainText('Не удалось войти');
    await expect(denied.getByRole('button', { name: 'Отправить письмо повторно' })).toHaveCount(0);
    await denied.close();
    clock(61);
    await page.clock.fastForward(61000);
    await page.getByRole('button', { name: 'Отправить письмо повторно' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    const current = token(email, 'verify');
    expect(current !== original).toBe(true);
    await openEmailAction(page, 'verify', original);
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
    await openEmailAction(page, 'reset', current);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(replacement);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(replacement);
    await page.getByRole('button', { name: 'Сохранить пароль ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
    await openEmailAction(page, 'verify', current);
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Теперь можно войти');
    expect((await context.cookies()).some(cookie => cookie.name === 'admitflow_access')).toBe(false);
    await login(page, email);
    // A separately registered unverified account gets an actually expired link.
    const expiredEmail = 'expired-verify-browser@example.org';
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill(expiredEmail);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(password);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(password);
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    clock(86500);
    await openEmailAction(page, 'verify', token(expiredEmail, 'verify'));
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
});

test('PostgreSQL CSRF and cookie isolation, refresh replay revocation and no browser secrets', async ({ page, context }) => {
    const email = 'replay-browser@example.org';
    await register(page, email); await login(page, email);
    const origin = 'http://127.0.0.1:5301', api = origin + '/api/v1/';
    const base = { 'X-Requested-With': 'abiturient', Origin: origin };
    const proof = (await (await context.request.get(api + 'auth/csrf', { headers: base })).json()).csrfToken as string;
    const headers = { ...base, 'X-CSRF-Token': proof };
    const before = (await context.cookies()).filter(cookie => cookie.name.startsWith('admitflow_'));
    for (const cookie of before) {
        expect(cookie.httpOnly).toBe(true); expect(cookie.sameSite).toBe('Lax');
        expect(cookie.path).toBe(cookie.name === 'admitflow_refresh' ? '/api/v1/auth' : '/api/v1');
    }
    const visible = await page.evaluate(() => ({ cookies: document.cookie, storage: JSON.stringify({ ...localStorage, ...sessionStorage }) }));
    expect(before.every(cookie => !visible.cookies.includes(cookie.value) && !visible.storage.includes(cookie.value))).toBe(true);
    expect(visible.storage.includes(password) || visible.storage.includes(email)).toBe(false);
    for (const unsafe of [base, { ...headers, 'X-CSRF-Token': 'x'.repeat(43) }, { ...headers, Origin: 'https://evil.invalid' }, { ...headers, 'Sec-Fetch-Site': 'cross-site' }, { Origin: origin, 'X-CSRF-Token': proof }]) {
        expect((await context.request.post(api + 'auth/logout', { headers: unsafe, data: {} })).status()).toBe(403);
    }
    const foreign = await context.browser()!.newContext();
    try {
        const foreignProof = (await (await foreign.request.get(api + 'auth/csrf', { headers: base })).json()).csrfToken as string;
        expect((await context.request.post(api + 'auth/logout', { headers: { ...base, 'X-CSRF-Token': foreignProof }, data: {} })).status()).toBe(403);
    } finally { await foreign.close(); }
    expect((await context.request.get(api + 'auth/session')).status()).toBe(200);
    expect((await context.request.post(api + 'auth/refresh', { headers, data: {} })).status()).toBe(200);
    const replay = await context.browser()!.newContext();
    try {
        await replay.addCookies(before);
        expect((await replay.request.post(api + 'auth/refresh', { headers, data: {} })).status()).toBe(401);
        expect((await context.request.get(api + 'auth/session')).status()).toBe(401);
    } finally { await replay.close(); }
    await page.reload(); await expect(page.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    expect((await context.request.post(api + 'session', { headers: base })).status()).toBe(204);
    const guest = (await context.cookies()).find(cookie => cookie.name === 'abiturient_session');
    if (!guest) throw Error('Guest cookie missing.');
    const forged = await context.browser()!.newContext();
    try {
        await forged.addCookies([{ ...guest, name: 'admitflow_access', path: '/api/v1' }, { ...guest, name: 'admitflow_refresh', path: '/api/v1/auth' }]);
        expect((await forged.request.get(api + 'auth/session')).status()).toBe(401);
    } finally { await forged.close(); }
});

test('PostgreSQL recovery enumeration privacy, expired reset and actual test-transport failure', async ({ page, context }) => {
    const email = 'recovery-negative-browser@example.org';
    await register(page, email); await login(page, email);
    const origin = 'http://127.0.0.1:5301', api = origin + '/api/v1/auth/';
    const base = { 'X-Requested-With': 'abiturient', Origin: origin };
    const proof = (await (await context.request.get(api + 'csrf', { headers: base })).json()).csrfToken as string;
    const headers = { ...base, 'X-CSRF-Token': proof };
    const missing = await context.request.post(api + 'recovery/request', { headers, data: { email: 'missing-browser@example.org' } });
    const existing = await context.request.post(api + 'recovery/request', { headers, data: { email } });
    expect(missing.status()).toBe(202); expect(existing.status()).toBe(202);
    expect((await missing.text()) === (await existing.text())).toBe(true);
    const expired = token(email, 'reset'); clock(1801);
    await openEmailAction(page, 'reset', expired);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(replacement);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(replacement);
    await page.getByRole('button', { name: 'Сохранить пароль ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
    clock(0);
    await login(page, email); // Expired recovery never changed the old password.
    mailMode('fail');
    await page.goto('/auth/recovery');
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByRole('button', { name: 'Получить инструкцию ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('недоступна');
    await expect(page.locator('.af-inline-success')).toHaveCount(0);
    await page.goto('/app/profile'); await expect(page.locator('#root')).toContainText(email);
});
