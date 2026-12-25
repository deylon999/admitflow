import { expect, test } from '@playwright/test';
import { clock, login, register } from './auth-live-support';

// The runtime owns the disposable database, mail and anonymized list fixture.
test.use({ screenshot: 'off', trace: 'off', video: 'off' });

for (const width of [390, 1440]) {
  test(`release demo at ${width}px uses registration, matching and published lists`, async ({ page }) => {
    test.setTimeout(60_000);
    clock(0);
    await page.setViewportSize({ width, height: 900 });
    const email = `release-demo-${width}@example.org`;
    await register(page, email);
    await login(page, email);

    const scores = [
      ['Русский язык', '80'], ['Математика (профильная)', '85'], ['Информатика', '90'],
    ];
    await page.getByLabel('ИМЯ', { exact: true }).fill('Демо');
    await page.getByLabel('ГОД ПОСТУПЛЕНИЯ', { exact: true }).fill('2026');
    await page.getByLabel('Согласен на обработку персональных данных').check();
    for (const [subject, points] of scores) {
      await page.getByRole('button', { name: '+ Добавить предмет' }).click();
      await page.getByLabel(`Балл: ${subject}`, { exact: true }).fill(points);
    }
    await page.getByRole('button', { name: 'Сохранить профиль' }).click();
    await expect(page.getByRole('status')).toContainText('Профиль сохранён на сервере');
    await page.reload();
    await expect(page.getByLabel('Балл: Информатика')).toHaveValue('90');

    await page.goto('/app/forecast?program=sgu-2026-4588');
    await expect(page.getByLabel('ПРОГРАММА')).toHaveValue('sgu-2026-4588');
    for (const [subject, points] of scores) await page.getByLabel(`Балл: ${subject}`, { exact: true }).fill(points);
    await page.getByRole('button', { name: 'Проверить допуск' }).click();
    const result = page.locator('.af-match-card');
    await expect(result.locator('.af-pill')).toHaveText('Подходит');
    await result.getByRole('link', { name: 'Открыть программу ↗' }).click();
    await expect(page).toHaveURL(/\/programs\/sgu-2026-4588$/);
    await expect(page.getByRole('link', { name: 'Проверить мои баллы ↗' })).toBeVisible();

    await page.goto('/app/competitions/sgu-2026-4588');
    await expect(page.getByRole('region', { name: 'Таблица конкурсного списка' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Официальный список ↗' })).toHaveAttribute('href', 'https://www.sgu.ru/svodka/4588');
    await expect(page.getByText('Архив 2026', { exact: true })).toBeVisible();

    const response = await page.request.get('/api/v1/coverage/national');
    expect(response.ok()).toBe(true);
    const report = await response.json();
    expect(report.lists.archiveGroups).toBeGreaterThan(0);
    await page.goto('/app/coverage');
    await expect(page.getByRole('heading', { name: 'Источники списков' })).toBeVisible();
    await expect(page.getByText('Из них архивных', { exact: true }).locator('..')).toHaveText(`Из них архивных${report.lists.archiveGroups}`);
    await expect(page.getByText('Со свежим текущим списком', { exact: true }).locator('..')).toHaveText(`Со свежим текущим списком${report.lists.freshGroups}`);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}
