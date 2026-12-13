import { expect, test, type BrowserContext, type Page } from '@playwright/test';

type Server = { user: string | null; expired: boolean; refreshes: number; posts: string[]; failure?: number; delay?: number };
const emptyProfile = () => ({ displayName: null, city: null, targetYear: null, exams: [], preferences: { theme: 'system', notifications: false }, consents: { personalData: false, notifications: false }, updatedAt: null });
async function mockAuth(context: BrowserContext) {
    const server: Server = { user: null, expired: false, refreshes: 0, posts: [] };
    const dto = () => ({ account: { id: server.user, email: `${server.user}@example.org`, emailVerified: true }, accessExpiresAt: '2026-11-13T12:15:00Z', absoluteExpiresAt: '2026-12-13T12:00:00Z' });
    await context.route('**/api/v1/account/profile**', async route => {
        const method = route.request().method();
        if (method === 'GET') return route.fulfill({ json: emptyProfile() });
        if (method === 'PUT') return route.fulfill({ json: { ...route.request().postDataJSON(), updatedAt: '2026-11-13T12:00:00Z' } });
        if (method === 'DELETE') return route.fulfill({ status: 204 });
        return route.fulfill({ status: 405, json: {} });
    });
    await context.route('**/api/v1/auth/**', async route => {
        const path = new URL(route.request().url()).pathname.split('/auth/')[1];
        const post = route.request().method() === 'POST';
        if (post) server.posts.push(path);
        if (server.delay && post) await new Promise(done => setTimeout(done, server.delay));
        const reply = (status: number, json?: unknown) => route.fulfill({ status, ...(status !== 204 ? { json: json ?? {} } : {}) });
        if (post && route.request().headers()['x-csrf-token'] !== 'c'.repeat(43)) return reply(403, { code: 'csrf_invalid' });
        if (post && server.failure) return route.fulfill({ status: server.failure, json: { code: server.failure === 429 ? 'rate_limited' : 'auth_unavailable', detail: 'PRIVATE-SECRET' }, headers: { 'Retry-After': '23' } });
        if (path === 'csrf') return reply(200, { csrfToken: 'c'.repeat(43) });
        if (path === 'session') return server.user ? server.expired ? reply(401, { code: 'access_expired' }) : reply(200, dto()) : reply(401, { code: 'not_authenticated' });
        if (path === 'login') { server.user = route.request().postDataJSON().email.split('@')[0]; return reply(200, dto()); }
        if (path === 'logout') { server.user = null; return reply(204); }
        if (path === 'refresh') { server.expired = false; server.refreshes++; return reply(200, dto()); }
        if (path === 'verification/confirm' || path === 'recovery/confirm') return reply(204);
        return reply(202, { message: 'Accepted', dispatch: 'accepted', retryAfterSeconds: 60 });
    });
    return server;
}
async function signIn(page: Page, email = 'alice@example.org') {
    await page.goto('/auth/login');
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
    await page.getByRole('button', { name: 'Войти ↗', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Мой аккаунт', exact: true })).toBeVisible();
}
test('protected routes redirect guests with a safe target and demo cannot bypass the guard', async ({ page, context }) => {
    const server = await mockAuth(context);
    await page.goto('/app/settings?mode=demo');
    await expect(page).toHaveURL(/\/auth\/login\?next=%2Fapp%2Fsettings$/);
    await expect(page.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await expect(page.getByText('Демонстрация интерфейса')).toHaveCount(0);
    await page.getByLabel('EMAIL', { exact: true }).fill('alice@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
    await page.getByRole('button', { name: 'Войти ↗' }).click();
    await expect(page).toHaveURL(/\/app\/settings$/);
    await expect(page.getByRole('heading', { name: 'Управляй своим пространством.' })).toBeVisible();
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(page).toHaveURL(/\/auth\/login\?next=%2Fapp%2Fsettings$/);
    expect(server.posts).toEqual(['login', 'logout']);
});
test('unsafe return targets fall back to the account page', async ({ page, context }) => {
    await mockAuth(context);
    await page.goto('/auth/login?next=' + encodeURIComponent('https://evil.example/app'));
    await page.getByLabel('EMAIL', { exact: true }).fill('alice@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
    await page.getByRole('button', { name: 'Войти ↗' }).click();
    await expect(page).toHaveURL(/\/app\/profile$/);
    await expect(page.getByRole('heading', { name: 'Мой аккаунт', exact: true })).toBeVisible();
});
test('expired account access refreshes once and keeps the protected target', async ({ page, context }) => {
    const server = await mockAuth(context); server.user = 'alice'; server.expired = true;
    await page.goto('/app/settings');
    await expect(page.getByRole('heading', { name: 'Управляй своим пространством.' })).toBeVisible();
    await expect(page).toHaveURL(/\/app\/settings$/);
    expect(server.refreshes).toBe(1);
});
test('guest user sections keep explicit guest access without account redirect', async ({ page }) => {
    await page.goto('/app/watchlist');
    await expect(page).toHaveURL(/\/app\/watchlist$/);
    await expect(page.getByRole('button', { name: 'Начать гостевую сессию' })).toBeVisible();
});
test('live login uses server proof, survives reload and server logout preserves guest storage', async ({ page, context }) => {
    const server = await mockAuth(context);
    await signIn(page);
    await page.evaluate(() => localStorage.setItem('admitflow-demo-tracked', '["guest-direction"]'));
    await page.reload();
    await expect(page.locator('#root')).toContainText('alice@example.org');
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(page.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await expect(page).toHaveURL(/\/auth\/login\?next=%2Fapp%2Fprofile$/);
    expect(server.posts).toEqual(['login', 'logout']);
    const storage = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }));
    expect(storage).toContain('guest-direction');
    expect(storage).not.toContain('alice@example.org');
    expect(storage).not.toContain('sufficiently');
    expect(storage).not.toContain('csrf');
});
test('registration validates matching long passwords, pending button blocks duplicates and success needs 202', async ({ page, context }) => {
    const server = await mockAuth(context); server.delay = 250;
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill('new@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill('another long phrase here');
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('не совпадают');
    expect(server.posts).toEqual([]);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill('a sufficiently long password');
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('button', { name: 'Отправляем…' })).toBeDisabled();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    await expect(page.getByLabel('ПАРОЛЬ', { exact: true })).toHaveValue('');
    expect(server.posts).toEqual(['register']);
});
for (const status of [403, 429, 503]) test(`recovery HTTP ${status} never reports email success or exposes detail`, async ({ page, context }) => {
    const server = await mockAuth(context); server.failure = status;
    await page.goto('/auth/recovery');
    await page.getByLabel('EMAIL', { exact: true }).fill('new@example.org');
    await page.getByRole('button', { name: 'Получить инструкцию ↗' }).click();
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.locator('.af-inline-success')).toHaveCount(0);
    await expect(page.locator('#root')).not.toContainText('PRIVATE-SECRET');
    if (status === 429) await expect(page.getByRole('alert')).toContainText('23 сек.');
});
test('email fragment is erased before requests, explicit confirmation only, no persistence', async ({ page, context }) => {
    const server = await mockAuth(context);
    const token = 't'.repeat(43);
    await page.goto('/auth/verify#token=' + token);
    await expect(page).toHaveURL(/\/auth\/verify$/);
    expect(server.posts).toEqual([]);
    await expect(page.locator('input')).toHaveCount(0);
    expect(await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).not.toContain(token);
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Теперь можно войти');
    expect(server.posts).toEqual(['verification/confirm']);
    await page.reload(); await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
    await page.goto('/auth/verify/#token=' + 'v'.repeat(43));
    await expect(page).toHaveURL(/\/auth\/verify$/);
    await expect(page.getByRole('button', { name: 'Подтвердить email ↗' })).toBeVisible();
    expect(server.posts).toEqual(['verification/confirm']);
});
test('reset accepts a fragment and requires matching password before backend mutation', async ({ page, context }) => {
    const server = await mockAuth(context);
    await page.goto('/auth/reset#token=' + 'r'.repeat(43));
    await expect(page).toHaveURL(/\/auth\/reset$/);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a new password phrase');
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill('a new password phrase');
    await page.getByRole('button', { name: 'Сохранить пароль ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Войдите с новым паролем');
    expect(server.posts).toEqual(['recovery/confirm']);
});
test('parallel tabs refresh once and reconcile logout and account switching', async ({ page, context }) => {
    const server = await mockAuth(context);
    await signIn(page);
    const other = await context.newPage();
    await other.goto('/app/profile'); await expect(other.locator('#root')).toContainText('alice@example.org');
    server.expired = true;
    await Promise.all([page.reload(), other.reload()]);
    await expect(page.locator('#root')).toContainText('alice@example.org');
    await expect(other.locator('#root')).toContainText('alice@example.org');
    expect(server.refreshes).toBe(1);
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(other.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await signIn(page, 'bob@example.org');
    await expect(other.locator('#root')).toContainText('bob@example.org');
    await expect(other.locator('#root')).not.toContainText('alice@example.org');
});
test('unavailable session is distinct from anonymous and Demo sends no auth requests', async ({ page, context }) => {
    let calls = 0;
    await context.route('**/api/v1/auth/**', route => { calls++; return route.fulfill({ status: 503, json: { code: 'auth_unavailable' } }); });
    await page.goto('/app/profile');
    await expect(page.getByRole('heading', { name: 'Не удалось проверить аккаунт' })).toBeVisible();
    const before = calls;
    await page.goto('/auth/login?mode=demo');
    await expect(page.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await page.getByLabel('EMAIL', { exact: true }).fill('demo@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('demo-password');
    await page.getByRole('button', { name: 'Войти ↗' }).click();
    await expect(page.locator('.af-inline-success')).toContainText('вход пока не подключён');
    expect(calls).toBe(before);
});

test('invalid credentials never refresh, create guest access or show a successful login', async ({ page, context }) => {
    const server = await mockAuth(context);
    await context.route('**/api/v1/auth/login', route => route.fulfill({ status: 401, json: { code: 'not_authenticated', detail: 'private@example.org' } }));
    let guestWrites = 0;
    page.on('request', req => { if (req.url().endsWith('/api/v1/session') && req.method() !== 'GET') guestWrites++; });
    await page.goto('/auth/login');
    await page.getByLabel('EMAIL', { exact: true }).fill('invalid@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('wrong-password');
    await page.getByRole('button', { name: 'Войти ↗' }).click();
    await expect(page.getByRole('alert')).toContainText('Не удалось войти');
    await expect(page.getByLabel('ПАРОЛЬ', { exact: true })).toHaveValue('');
    expect(server.refreshes).toBe(0); expect(guestWrites).toBe(0);
    await expect(page).toHaveURL(/\/auth\/login$/);
});
test('login does not trust POST when subsequent server session belongs to another user', async ({ page, context }) => {
    await mockAuth(context);
    await context.route('**/api/v1/auth/login', route => route.fulfill({ status: 200, json: { account: { id: 'claimed', email: 'claimed@example.org', emailVerified: true }, accessExpiresAt: '2026-11-13T12:15:00Z', absoluteExpiresAt: '2026-12-13T12:00:00Z' } }));
    await page.goto('/auth/login');
    await page.getByLabel('EMAIL', { exact: true }).fill('claimed@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('wrong-password');
    await page.getByRole('button', { name: 'Войти ↗' }).click();
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page).toHaveURL(/\/auth\/login$/);
    await expect(page.locator('#root')).not.toContainText('Мой аккаунт');
});
test('peer clears private content before a slow logout completes', async ({ page, context }) => {
    const server = await mockAuth(context);
    await signIn(page);
    const other = await context.newPage(); await other.goto('/app/profile');
    await expect(other.locator('#root')).toContainText('alice@example.org');
    server.delay = 800;
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(other.locator('#root')).not.toContainText('alice@example.org');
    await expect(other.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
});
test('expired refresh is terminal, a failed refresh is never looped', async ({ page, context }) => {
    const server = await mockAuth(context); server.user = 'alice'; server.expired = true;
    let refreshes = 0;
    await context.route('**/api/v1/auth/refresh', route => { refreshes++; return route.fulfill({ status: 401, json: { code: 'not_authenticated' } }); });
    await page.goto('/app/profile');
    await expect(page.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await expect(page).toHaveURL(/\/auth\/login\?next=%2Fapp%2Fprofile$/);
    expect(refreshes).toBe(1);
    await expect(page.locator('#root')).not.toContainText('alice@example.org');
});
test('without cross-tab locking expired access requires re-login rather than unsafe refresh', async ({ page, context }) => {
    const server = await mockAuth(context); server.user = 'alice'; server.expired = true;
    await page.addInitScript(() => Object.defineProperty(navigator, 'locks', { value: undefined, configurable: true }));
    await page.goto('/app/profile');
    await expect(page.getByRole('alert')).toContainText('Web Locks');
    expect(server.refreshes).toBe(0);
});
test('failed logout hides private state but does not claim server revocation', async ({ page, context }) => {
    const server = await mockAuth(context); await signIn(page); server.failure = 503;
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(page.getByRole('heading', { name: 'Не удалось проверить аккаунт' })).toBeVisible();
    expect(server.user).toBe('alice');
    await expect(page.locator('#root')).not.toContainText('alice@example.org');
});
for (const url of ['/auth/verify?token=unsafe', '/auth/reset#token=short', '/auth/verify#token=' + 'x'.repeat(43) + '&token=' + 'y'.repeat(43)]) test(`malformed or query credential is removed and cannot submit: ${url.slice(0, 40)}`, async ({ page, context }) => {
    const server = await mockAuth(context);
    await page.goto(url);
    await expect(page).toHaveURL(/\/auth\/(verify|reset)$/);
    await expect(page.getByRole('alert')).toContainText('Ссылка недействительна');
    await expect(page.locator('form')).toHaveCount(0);
    expect(server.posts).toEqual([]);
});
test('route exit cancels a slow form without showing success on the next route', async ({ page, context }) => {
    const server = await mockAuth(context); server.delay = 600;
    await page.goto('/auth/recovery');
    await page.getByLabel('EMAIL', { exact: true }).fill('slow@example.org');
    await page.getByRole('button', { name: 'Получить инструкцию ↗' }).click();
    await page.getByRole('link', { name: 'Войти', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await expect(page.locator('.af-inline-success')).toHaveCount(0);
    await expect(page.getByLabel('ПАРОЛЬ', { exact: true })).toHaveValue('');
});

test('BroadcastChannel synchronises account transitions when storage writes are blocked', async ({ page, context }) => {
    const server = await mockAuth(context);
    await context.addInitScript(() => { Storage.prototype.setItem = () => { throw new Error('Storage unavailable'); }; });
    const other = await context.newPage(); await other.goto('/app/profile');
    await expect(other.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
    await signIn(page);
    await expect(other.locator('#root')).toContainText('alice@example.org');
    server.delay = 500;
    await page.getByRole('button', { name: 'Выйти из аккаунта' }).click();
    await expect(other.locator('#root')).not.toContainText('alice@example.org');
    await expect(other.getByRole('heading', { name: 'С возвращением!' })).toBeVisible();
});


test('a long valid account email stays inside the mobile layout', async ({ page, context }) => {
    const server = await mockAuth(context); server.user = 'a'.repeat(64);
    await page.setViewportSize({ width: 390, height: 900 });
    await page.goto('/app/profile');
    await expect(page.locator('#root')).toContainText(server.user + '@example.org');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

// The anonymous contract returns 202 even when mail is suppressed by a soft budget.
for (const mode of ['login', 'register'] as const) {
    for (const outcome of [202, 200, 503, 403, 429, 'network'] as const) test(`${mode}: resend hidden before and after ${outcome}`, async ({ page, context }) => {
        const server = await mockAuth(context);
        await context.route(`**/api/v1/auth/${mode}`, route => outcome === 'network' ? route.abort('failed') : route.fulfill({ status: outcome, json: outcome === 202 ? { message: 'Accepted' } : { code: 'auth_unavailable' } }));
        await page.goto(`/auth/${mode}`);
        const resend = page.getByRole('button', { name: /Повторить письмо|Отправить письмо повторно/ });
        await expect(resend).toHaveCount(0);
        await page.getByLabel('EMAIL', { exact: true }).fill('arbitrary@example.org');
        await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
        if (mode === 'register') await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill('a sufficiently long password');
        await page.locator('button[type="submit"]').click();
        if (outcome === 202 && mode === 'register') await expect(page.getByRole('status')).toContainText('Запрос принят');
        else {
            await expect(page.getByRole('alert')).toBeVisible();
            await expect(page.locator('.af-inline-success')).toHaveCount(0);
        }
        await expect(resend).toHaveCount(0);
        await page.getByLabel('EMAIL', { exact: true }).fill('another@example.org');
        await expect(resend).toHaveCount(0);
        expect(server.posts).not.toContain('verification/request');
    });
}

for (const width of [390, 1440]) test(`auth feedback at ${width}px distinguishes errors from acceptance`, async ({ page, context }, testInfo) => {
    const server = await mockAuth(context); server.failure = 503;
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/auth/recovery');
    await page.getByLabel('EMAIL', { exact: true }).fill('arbitrary@example.org');
    await page.locator('button[type="submit"]').click();
    const alert = page.getByRole('alert');
    await expect(alert).toHaveCSS('color', 'rgb(161, 38, 34)');
    await expect(alert).toHaveCSS('background-color', 'rgb(255, 242, 241)');
    await expect(alert).toHaveCSS('border-top-color', 'rgb(239, 197, 194)');
    await expect(alert).toHaveCSS('animation-name', 'none');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await testInfo.attach(`auth-error-${width}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    server.failure = undefined;
    await page.locator('button[type="submit"]').click();
    await expect(alert).toHaveCount(0);
    const accepted = page.locator('.af-inline-success');
    await expect(accepted).toContainText('Запрос принят');
    await expect(accepted).not.toHaveCSS('background-color', 'rgb(255, 242, 241)');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await testInfo.attach(`auth-accepted-${width}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    // An error following acceptance must remove the stale success notice.
    server.failure = 503;
    await page.locator('button[type="submit"]').click();
    await expect(alert).toBeVisible();
    await expect(accepted).toHaveCount(0);
});

test('identical errors animate twice and ordinary edits preserve the notice node', async ({ page, context }) => {
    const server = await mockAuth(context); server.failure = 503;
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.goto('/auth/recovery');
    await page.evaluate(() => {
        document.documentElement.dataset.authAnimations = '0';
        document.addEventListener('animationstart', event => {
            if ((event as AnimationEvent).animationName === 'af-auth-notice-in') {
                document.documentElement.dataset.authAnimations = String(Number(document.documentElement.dataset.authAnimations) + 1);
            }
        });
    });
    await page.getByLabel('EMAIL', { exact: true }).fill('arbitrary@example.org');
    for (const count of [1, 2]) {
        await page.locator('button[type="submit"]').click();
        await expect(page.getByRole('alert')).toContainText('Авторизация временно недоступна');
        await expect(page.getByRole('alert')).toHaveCSS('animation-duration', '0.225s');
        await expect(page.locator('html')).toHaveAttribute('data-auth-animations', String(count));
    }
    const first = await page.getByRole('alert').elementHandle();
    await page.getByLabel('EMAIL', { exact: true }).fill('edited@example.org');
    expect(await first!.evaluate(node => node === document.querySelector('[role="alert"]'))).toBe(true);
    await expect(page.locator('html')).toHaveAttribute('data-auth-animations', '2');
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill('arbitrary@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill('different long password');
    await page.locator('button[type="submit"]').click();
    await expect(page.getByRole('alert')).toContainText('Пароли не совпадают');
    const validation = await page.getByRole('alert').elementHandle();
    await page.locator('button[type="submit"]').click();
    expect(await validation!.evaluate(node => node.isConnected)).toBe(false);
    await expect(page.getByRole('alert')).toContainText('Пароли не совпадают');
});

async function submitRegistration(page: Page) {
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill('controlled@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill('a sufficiently long password');
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
}

for (const width of [390, 1440]) test(`explicit receipt enables centered resend after cooldown at ${width}px`, async ({ page, context }, testInfo) => {
    const server = await mockAuth(context);
    await page.setViewportSize({ width, height: 900 });
    await page.clock.install();
    await submitRegistration(page);
    const resend = page.getByRole('button', { name: 'Отправить письмо повторно', exact: true });
    await expect(resend).toBeVisible();
    await expect(resend).toBeDisabled();
    const button = await resend.boundingBox(), form = await page.locator('.af-auth-form').boundingBox();
    expect(Math.abs(button!.x + button!.width / 2 - form!.x - form!.width / 2)).toBeLessThan(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await testInfo.attach(`auth-resend-${width}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    await page.clock.fastForward(61000);
    await expect(resend).toBeEnabled();
    server.delay = 300;
    await resend.click();
    await expect(resend).toBeDisabled();
    await expect(page.locator('.af-inline-success')).toContainText('Почтовый сервер принял письмо');
    expect(server.posts).toEqual(['register', 'verification/request']);
    await expect(resend).toBeDisabled();
    // A new address must not inherit the previous address's dispatch stage.
    await page.getByLabel('EMAIL', { exact: true }).fill('another@example.org');
    await expect(resend).toHaveCount(0);
    await page.reload();
    await expect(resend).toHaveCount(0);
});

for (const outcome of ['503', '429', 'network', 'suppressed', 'legacy'] as const) test(`resend ${outcome} never claims another successful submission`, async ({ page, context }) => {
    const server = await mockAuth(context);
    await page.clock.install();
    await submitRegistration(page);
    const resend = page.getByRole('button', { name: 'Отправить письмо повторно', exact: true });
    await page.clock.fastForward(61000);
    await expect(resend).toBeEnabled();
    await context.route('**/api/v1/auth/verification/request', route => {
        if (outcome === 'network') return route.abort('failed');
        if (outcome === 'legacy') return route.fulfill({ status: 202, json: { message: 'Accepted' } });
        if (outcome === 'suppressed') return route.fulfill({ status: 202, json: { message: 'Accepted', dispatch: 'suppressed', retryAfterSeconds: 3600 } });
        return route.fulfill({ status: Number(outcome), json: { code: outcome === '429' ? 'rate_limited' : 'auth_unavailable' }, headers: { 'Retry-After': '60' } });
    });
    await resend.click();
    if (outcome === 'suppressed') await expect(page.getByRole('status')).toContainText('письмо сейчас не отправлено');
    else if (outcome === 'legacy') await expect(page.getByRole('status')).toContainText('Если адрес подходит');
    else await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.locator('.af-inline-success')).toHaveCount(0);
    await expect(resend).toBeDisabled();
    expect(server.posts).toEqual(['register']);
    // Receipt remains usable for a later retry after a temporary failure.
    await context.unroute('**/api/v1/auth/verification/request');
    await page.clock.fastForward(outcome === 'suppressed' ? 3601000 : 61000);
    await expect(resend).toBeEnabled();
    await resend.click();
    await expect(page.locator('.af-inline-success')).toContainText('Почтовый сервер принял письмо');
    await expect(page.getByRole('alert')).toHaveCount(0);
});

for (const receipt of [
    { dispatch: 'suppressed', retryAfterSeconds: 3600 },
    { dispatch: 'accepted', retryAfterSeconds: -1 },
    { dispatch: 'accepted' },
]) test(`initial receipt ${JSON.stringify(receipt)} cannot unlock resend`, async ({ page, context }) => {
    await mockAuth(context);
    await context.route('**/api/v1/auth/register', route => route.fulfill({ status: 202, json: { message: 'Accepted', ...receipt } }));
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill('controlled@example.org');
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill('a sufficiently long password');
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill('a sufficiently long password');
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    if (receipt.dispatch === 'suppressed') await expect(page.getByRole('status')).toContainText('письмо сейчас не отправлено');
    else await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Отправить письмо повторно' })).toHaveCount(0);
    await expect(page.locator('.af-inline-success')).toHaveCount(0);
});

test('settings save the notification refresh interval and the open feed applies it', async ({ context, page }) => {
    const server = await mockAuth(context);
    server.user = 'alice';
    await page.clock.install({ time: new Date('2026-11-13T12:05:00Z') });
    let profile = { ...emptyProfile(), preferences: { theme: 'system', notifications: false, notificationRefresh: 'manual' } };
    await context.route('**/api/v1/account/profile', async route => {
        if (route.request().method() === 'PUT') profile = { ...profile, ...route.request().postDataJSON() };
        return route.fulfill({ json: profile });
    });
    let reads = 0;
    await context.route('**/api/v1/changes', route => {
        reads++;
        return route.fulfill({ json: { items: [], total: 0, unreadCount: 0, nextCursor: null } });
    });
    await page.goto('/app/settings');
    await page.getByLabel('Показывать изменения по выбранным программам').check();
    await page.getByLabel('Проверять новые уведомления').selectOption('minute');
    await page.getByRole('button', { name: 'Сохранить настройки' }).click();
    await expect(page.getByText('Настройки сохранены на сервере.')).toBeVisible();
    expect(profile.preferences.notificationRefresh).toBe('minute');
    await page.reload();
    await expect(page.getByLabel('Проверять новые уведомления')).toHaveValue('minute');
    const preferenceLoaded = page.waitForResponse('**/api/v1/account/profile');
    await page.goto('/app/notifications');
    await preferenceLoaded;
    await expect(page.getByText('Изменений пока нет')).toBeVisible();
    const before = reads;
    await page.clock.runFor(60_100);
    await expect.poll(() => reads).toBeGreaterThan(before);
    let dashboardReads = 0;
    await context.route('**/api/v1/changes?limit=1', route => {
        dashboardReads++;
        const items = dashboardReads > 1
            ? [{ id: 'event-dashboard', title: 'Изменение позиции', createdAt: '2026-11-13T12:05:00Z', seenAt: null }]
            : [];
        return route.fulfill({ json: { items, total: items.length, unreadCount: items.length, nextCursor: null } });
    });
    const dashboardPreferenceLoaded = page.waitForResponse('**/api/v1/account/profile');
    await page.goto('/app');
    await dashboardPreferenceLoaded;
    await expect.poll(() => dashboardReads).toBe(1);
    await page.clock.runFor(60_100);
    await expect(page.getByRole('link', { name: /Непрочитанных уведомлений: 1/ })).toBeVisible();
});
