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

test('registration and exam validation identify and focus the affected field', async ({ page }, info) => {
  await page.setViewportSize(viewports[0]);
  await page.goto('/auth/register');
  await page.getByLabel('EMAIL', { exact: true }).fill('keyboard@example.org');
  const password = page.getByLabel('ПАРОЛЬ', { exact: true });
  const confirmation = page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ', { exact: true });
  await password.fill('a long fixture password');
  await password.focus();
  await page.keyboard.press('Tab');
  await expect(confirmation).toBeFocused();
  await confirmation.fill('a different fixture password');
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Создать аккаунт ↗' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(confirmation).toBeFocused();
  await expect(confirmation).toHaveAttribute('aria-invalid', 'true');
  await expect(confirmation).toHaveAccessibleDescription('Пароли не совпадают.');
  await expect(confirmation).toHaveValue('a different fixture password');
  await page.screenshot({ path: info.outputPath('registration-validation-320.png'), fullPage: true });
  await confirmation.fill('a long fixture password');
  await expect(confirmation).not.toHaveAttribute('aria-invalid', 'true');
  await page.keyboard.press('Shift+Tab');
  await expect(password).toBeFocused();

  await page.goto('/app/forecast');
  const score = page.getByRole('textbox', { name: 'Балл: Математика (профильная)', exact: true });
  await score.fill('101');
  await score.press('Enter');
  await expect(score).toBeFocused();
  await expect(score).toHaveAccessibleDescription('Баллы должны быть целыми числами от 0 до 100.');
  await page.screenshot({ path: info.outputPath('exam-validation-320.png'), fullPage: true });
  await score.fill('90');
  await score.press('Enter');
  await expect(page.getByRole('heading', { name: 'Персональная проверка' })).toBeFocused();
  await expect(page.getByRole('alert')).toHaveCount(0);
});
