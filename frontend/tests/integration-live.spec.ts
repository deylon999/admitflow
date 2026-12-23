import { expect, test } from '@playwright/test';
import { runtimeRoutes } from './routes';

test('runtime route inventory opens and reloads without production demo content', async ({ page }) => {
  test.setTimeout(180_000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));

  for (const route of runtimeRoutes) {
    await test.step(route, async () => {
      expect((await page.goto(route))?.status()).toBe(200);
      await expect(page.locator('#root h1, #root h2').first()).toBeVisible();
      await expect(page.getByText('Демонстрация интерфейса', { exact: true })).toHaveCount(0);
      await expect(page.locator('.chance-metric, .calc-form, .af-inline-success')).toHaveCount(0);
      await page.reload();
      await expect(page.locator('#root h1, #root h2').first()).toBeVisible();
    });
  }
  await page.goto('/faq');
  await page.goto('/how-it-works');
  await page.goBack();
  await expect(page).toHaveURL(/\/faq$/);
  await page.goForward();
  await expect(page.getByRole('heading', { name: 'Как проверяем требования ЕГЭ' })).toBeVisible();
  expect(errors).toEqual([]);
});

test('coverage shows the live values and recovers after a network failure', async ({ page }) => {
  const snapshot = await page.request.get('/api/v1/coverage');
  expect(snapshot.status()).toBe(200);
  const expected = await snapshot.json();
  await page.route('**/api/v1/coverage', route => route.abort());
  await page.goto('/');
  const coverage = page.getByRole('region', { name: 'Подтверждённое покрытие' });
  await expect(coverage.getByRole('alert')).toContainText('Не удалось загрузить данные');
  await expect(coverage.locator('.stat')).toHaveCount(0);
  await page.unroute('**/api/v1/coverage');
  await coverage.getByRole('button', { name: 'Повторить' }).click();
  await expect(coverage.locator('.stat strong')).toHaveText([
    expected.catalogUniversities, expected.registeredSources, expected.freshGroups, expected.archiveImportedGroups,
  ].map(value => Number(value).toLocaleString('ru-RU')));
});

test('key routes render at mobile, tablet and desktop breakpoints', async ({ page }, info) => {
  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/');
    await expect(page.getByRole('region', { name: 'Подтверждённое покрытие' }).locator('.stat')).toHaveCount(4);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({ path: info.outputPath(`landing-${width}.png`), fullPage: true });
    await page.goto('/universities');
    await expect(page.locator('.af-program-card').first()).toBeVisible();
    await page.screenshot({ path: info.outputPath(`universities-${width}.png`), fullPage: true });
    await page.goto('/app/forecast');
    await expect(page.getByRole('heading', { name: 'Какие направления подходят по твоим баллам?' })).toBeVisible();
    await expect(page.getByLabel('ПРОГРАММА')).toBeVisible();
    await page.screenshot({ path: info.outputPath(`exam-check-${width}.png`), fullPage: true });
  }
});

test('historical competition URL uses the real API unless demo is explicitly selected', async ({ page }) => {
  const response = page.waitForResponse(item => new URL(item.url()).pathname === '/api/v1/competitions/mtuci-se');
  await page.goto('/app/competitions/mtuci-se/competitors');
  expect((await response).status()).toBe(404);
  await expect(page.getByRole('heading', { name: 'Запись не найдена' })).toBeVisible();
  await page.goto('/app/competitions/mtuci-se/competitors?mode=demo');
  await expect(page.getByRole('heading', { name: 'Демонстрация интерфейса' })).toBeVisible();
});
