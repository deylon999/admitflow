import { expect, test } from '@playwright/test';
import { runtimeRoutes, slug } from './routes';

const viewports = [
  { width: 320, height: 800 },
  { width: 390, height: 844 },
  { width: 768, height: 1024 },
  { width: 1440, height: 900 },
];

for (const viewport of viewports) {
  test.describe(`v3 at ${viewport.width} × ${viewport.height}`, () => {
    test.use({ viewport });

    test('route content, navigation and document width', async ({ page }, info) => {
      test.setTimeout(180_000);
      const errors: string[] = [];
      page.on('pageerror', error => errors.push(error.message));

      for (const route of runtimeRoutes) {
        await test.step(route, async () => {
          expect((await page.goto(route))?.status()).toBe(200);
          const main = page.getByRole('main');
          await expect(main.getByRole('heading').first()).toBeVisible();
          await expect(page.getByRole('link', { name: /абитуриент|admitflow/i }).first()).toBeVisible();
          await expect(page.getByText('Демонстрация интерфейса', { exact: true })).toHaveCount(0);
          await expect(page.getByText('Получаем сведения с сервера.', { exact: true })).toHaveCount(0);
          const geometry = await page.evaluate(async () => {
            await document.fonts.ready;
            const width = document.documentElement.clientWidth;
            const offenders = [...document.querySelectorAll('#root *')].filter(element => {
              const { right } = element.getBoundingClientRect();
              return right > width + 1 && getComputedStyle(element).position !== 'absolute';
            }).slice(0, 8).map(element => `${element.tagName}.${element.getAttribute('class') ?? ''}`);
            return { width, scrollWidth: document.documentElement.scrollWidth, offenders };
          });
          await page.screenshot({ path: info.outputPath(`${slug(route)}.png`), fullPage: true });
          expect.soft(geometry.scrollWidth, `${route} — ${geometry.offenders.join(', ')}`).toBeLessThanOrEqual(geometry.width);
        });
      }
      expect(errors).toEqual([]);
    });
  });
}

test('mobile menus expose every navigation destination and restore focus on Escape', async ({ page }, info) => {
  await page.setViewportSize(viewports[0]);
  await page.goto('/');
  const toggle = page.getByRole('button', { name: 'Меню', exact: true });
  const menu = page.getByRole('navigation', { name: 'Меню', exact: true });
  await toggle.focus();
  await page.keyboard.press('Space');
  await expect(menu.getByRole('link')).toHaveCount(5);
  await page.screenshot({ path: info.outputPath('landing-menu-320.png') });
  await page.keyboard.press('Tab');
  await expect(menu.getByRole('link', { name: 'Возможности' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
  await expect(toggle).toBeFocused();

  await page.goto('/programs');
  await toggle.focus();
  await page.keyboard.press('Enter');
  await expect(menu.getByRole('link', { name: 'Направления', exact: true })).toHaveAttribute('aria-current', 'page');
  await page.screenshot({ path: info.outputPath('app-menu-320.png') });
  await menu.getByRole('link', { name: 'Конкурсные списки', exact: true }).press('Enter');
  await expect(page).toHaveURL(/\/app\/competitions$/);
  await expect(menu).toBeHidden();
  await page.goBack();
  await expect(page).toHaveURL(/\/programs$/);
  await page.goForward();
  await expect(page).toHaveURL(/\/app\/competitions$/);
});
