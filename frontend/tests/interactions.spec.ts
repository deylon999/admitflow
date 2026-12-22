import { test, expect } from '@playwright/test';

test('live landing navigates to the real admissions requirements checker',async({page})=>{
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Найдите направление.*по своим баллам/ })).toBeVisible();
  await expect(page.getByText('Пока недоступен', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('navigation', { name: 'Разделы сервиса' }).getByRole('link')).toHaveCount(4);
  await expect(page.getByText('74%', { exact: true })).toHaveCount(0);
  await expect(page.locator('.calc-form, .competitors-card tbody')).toHaveCount(0);
  await page.locator('.af-intro').getByRole('link', { name: 'Перейти к подбору' }).click();
  await expect(page.getByRole('heading', { name: 'Какие направления подходят по твоим баллам?' })).toBeVisible();
});

test('explicit landing demo retains the original calculator, tabs and FAQ',async({page})=>{
  await page.goto('/?mode=demo');
  await expect(page.getByText('Демонстрация интерфейса.', { exact: true })).toBeVisible();
  await expect(page.locator('.hero h1')).toHaveText('Оцени шансына поступлениес точнымпрогнозом');
  await expect(page.locator('.chance-metric strong')).toHaveText('74%');
  await page.getByRole('button',{name:'Рассчитать прогноз',exact:false}).click();
  await expect(page.locator('.calc-message')).toContainText('Пример результата: 74%');
  await page.locator('.competitors-tabs').getByRole('button',{name:'Динамика',exact:true}).click();
  await expect(page.locator('.tab-placeholder')).toContainText('Позиция обновляется');
  const faq=page.locator('.faq-item').nth(1).getByRole('button');await faq.click();await expect(faq).toHaveAttribute('aria-expanded','true');await faq.click();await expect(faq).toHaveAttribute('aria-expanded','false');
});

test('tracking toggles persist in localStorage across page transitions and reload',async({page})=>{
  await page.goto('/app/watchlist?mode=demo');await expect(page.locator('.af-program-card')).toHaveCount(3);
  await page.locator('.af-track-button').first().click();await expect(page.locator('.af-program-card')).toHaveCount(2);await page.reload();await expect(page.locator('.af-program-card')).toHaveCount(2);
  await page.goto('/app/watchlist/add?mode=demo');await page.getByPlaceholder('МТУСИ, программная инженерия...').fill('МТУСИ');await page.getByRole('button',{name:'+ Следить',exact:true}).click();
  await page.locator('.af-sidebar').getByRole('link',{name:'Мои направления',exact:false}).click();await expect(page.locator('.af-program-card')).toHaveCount(3);
});

test('exam scores update sum and result navigation works',async({page})=>{
  await page.goto('/app/forecast?mode=demo');await page.getByLabel('Профильная математика',{exact:true}).fill('80');await expect(page.locator('.af-form-footer')).toContainText('267');
  await page.getByRole('link',{name:'Посмотреть прогноз',exact:false}).click();await expect(page).toHaveURL(/\/app\/forecast\/example\?mode=demo$/);await expect(page.locator('.af-spotlight')).toContainText('74%');
});

test('competition table search and original tabs filter participants',async({page})=>{
  await page.goto('/app/competitions/mtuci-se?mode=demo');await expect(page.locator('tbody tr')).toHaveCount(13);
  await page.getByRole('button',{name:'Ваше заявление',exact:true}).click();await expect(page.locator('tbody tr')).toHaveCount(1);await expect(page.locator('tbody')).toContainText('ВЫ');
  await page.getByRole('button',{name:'Все',exact:true}).click();await page.getByLabel('Поиск кода абитуриента').fill('no-match');await expect(page.locator('tbody tr')).toHaveCount(0);
});

test('comparison starts empty and never fills the choice with demo programs', async ({ page }) => {
  await page.goto('/app/compare?mode=demo');
  await expect(page.getByRole('heading', { name: 'Выбери минимум 2 программы' })).toBeVisible();
  await expect(page.getByRole('checkbox')).toHaveCount(0);
  await expect(page.getByRole('table', { name: 'Сравнение программ' })).toHaveCount(0);
});

test('exam analytics switches subject without inventing new behavior',async({page})=>{
  await page.goto('/ege-analytics?mode=demo');const before=await page.locator('.af-distribution-layout').innerHTML();
  await page.getByRole('button',{name:'Математика',exact:true}).click();await expect(page.getByRole('button',{name:'Математика',exact:true})).toHaveClass(/is-active/);expect(await page.locator('.af-distribution-layout').innerHTML()).not.toBe(before);
});

test('account demo mode no longer bypasses the account guard',async({page})=>{
  await page.goto('/app/profile?mode=demo');
  await expect(page.getByLabel('ИМЯ',{exact:true})).toHaveCount(0);
  await expect(page.getByText('Демо: изменения не сохраняются на сервере.')).toHaveCount(0);
  await page.goto('/app/settings?mode=demo');
  await expect(page.getByRole('button',{name:'Очистить мои данные',exact:true})).toHaveCount(0);
  await expect(page.locator('.af-field select')).toHaveCount(0);
});

for(const mode of ['login','register','recovery'])test(`auth ${mode}: original form shows its client-only response`,async({page})=>{
  await page.goto(`/auth/${mode}?mode=demo`);await page.getByLabel('EMAIL',{exact:true}).fill('test@example.org');for(const field of await page.locator('input[type=password]').all())await field.fill('password123');await page.locator('button[type=submit]').click();await expect(page.locator('.af-inline-success')).toContainText('вход пока не подключён');
});

test('SPA links, back/forward and source mobile navigation work',async({page})=>{
  await page.goto('/');await page.locator('.header-actions .button-primary').click();await expect(page).toHaveURL(/\/app\/forecast$/);await page.goBack();await expect(page.locator('.af-intro h1')).toBeVisible();await page.goForward();await expect(page.getByRole('heading',{name:'Какие направления подходят по твоим баллам?'})).toBeVisible();
  await page.setViewportSize({width:390,height:844});await expect(page.locator('.af-mobile-nav')).toBeVisible();await page.locator('.af-mobile-nav a[href="/universities"]').click();await expect(page).toHaveURL(/\/universities$/);
});

for (const width of [390, 1440]) test('landing menu opens distinct pages at ' + width, async ({ page }) => {
  await page.setViewportSize({ width, height: 1080 });
  for (const [label, slug] of [['Возможности', 'features'], ['Как это работает', 'how-it-works'], ['Примеры', 'examples'], ['Вопросы', 'faq']]) {
    await page.goto('/');
    if (width === 390) await page.getByRole('button', { name: 'Меню' }).click();
    const nav = page.getByRole('navigation', { name: width === 390 ? 'Меню' : 'Главное меню', exact: true });
    await nav.getByRole('link', { name: label }).click();
    await expect(page).toHaveURL(new RegExp('/' + slug + '$'));
    await expect(page.locator('main h1')).toBeVisible();
    await page.goBack();
    await expect(page.locator('#hero-title')).toBeVisible();
    await page.goto('/#' + slug);
    await expect(page).toHaveURL(new RegExp('/' + slug + '$'));
  }
});

test('retry and login have a gap on account failure', async ({ page }) => {
  await page.route('**/api/v1/auth/session', route => route.fulfill({ status: 503, json: {} }));
  await page.goto('/app/profile');
  const alert = page.getByRole('alert');
  const retry = alert.getByRole('button', { name: 'Повторить' });
  await expect(retry).toBeVisible();
  for (const width of [320, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const a = (await retry.boundingBox())!;
    const b = (await alert.getByRole('link', { name: 'Войти' }).boundingBox())!;
    expect(Math.max(b.x - a.x - a.width, b.y - a.y - a.height)).toBeGreaterThanOrEqual(10);
  }
});
