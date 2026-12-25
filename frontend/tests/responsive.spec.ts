import { readFileSync } from 'node:fs';
import { expect, test, type Locator } from '@playwright/test';
import { runtimeRoutes, slug } from './routes';

const viewports = [
  { width: 320, height: 800 },
  { width: 390, height: 844 },
  { width: 768, height: 1024 },
  { width: 1024, height: 900 },
  { width: 1440, height: 900 },
];

const routeControls: Record<string, (main: Locator) => Locator> = {
  '/': main => main.getByRole('region', { name: 'Подтверждённое покрытие' }).locator('.stat').first(),
  '/universities': main => main.getByRole('navigation', { name: 'Страницы каталога' }),
  '/universities/sgu-saratov': main => main.getByRole('heading', { name: 'Программы университета' }),
  '/programs': main => main.getByPlaceholder('Поиск по названию или коду'),
  '/programs/sgu-2026-4588': main => main.getByRole('link', { name: 'Проверить мои баллы ↗' }),
  '/auth/login': main => main.getByRole('button', { name: 'Войти ↗' }),
  '/auth/register': main => main.getByRole('button', { name: 'Создать аккаунт ↗' }),
  '/auth/recovery': main => main.getByRole('button', { name: 'Получить инструкцию ↗' }),
  '/auth/verify': main => main.getByRole('link', { name: 'Запросить новую ссылку' }),
  '/auth/reset': main => main.getByRole('link', { name: 'Запросить новую ссылку' }),
  '/app/forecast': main => main.getByRole('button', { name: 'Проверить допуск' }),
  '/app/watchlist/add': main => main.getByRole('textbox', { name: 'Поиск конкурса' }),
  '/app/competitions': main => main.getByRole('heading', { name: 'Конкурсные списки', exact: true }),
  '/app/coverage': main => main.getByRole('region', { name: 'Таблица покрытия по регионам' }),
  '/app/sources': main => main.getByRole('link', { name: 'Покрытие вузов России ↗' }),
  '/not-found': main => main.getByRole('link', { name: 'Каталог ↗' }),
};

test('every static route in the router has a viewport example', () => {
  const sources = ['src/App.tsx', 'src/app/PublicRoute.tsx', 'src/app/PrivateRoute.tsx'];
  const declared = sources.flatMap(source => [...readFileSync(source, 'utf8').matchAll(/(?:pathname\s*===\s*|case\s+)'(\/[^']*)'/g)]
    .map(match => match[1]));
  expect(runtimeRoutes).toEqual(expect.arrayContaining([...new Set(declared)]));
});

test('small landing and mobile navigation labels meet normal-text contrast', async ({ page }) => {
  await page.setViewportSize(viewports[0]);
  function contrast(label: Element, backgroundSelector: string) {
    function luminance(color: string) {
      const channels = color.match(/\d+/g)!.slice(0, 3).map(value => Number(value) / 255)
        .map(channel => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
      return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
    }
    const text = luminance(getComputedStyle(label).color);
    const background = luminance(getComputedStyle(label.closest(backgroundSelector)!).backgroundColor);
    return (Math.max(text, background) + 0.05) / (Math.min(text, background) + 0.05);
  }
  await page.goto('/');
  expect(await page.locator('.af-intro nav span').first().evaluate(contrast, '.af-intro nav')).toBeGreaterThanOrEqual(4.5);
  expect(await page.locator('.stats-strip .stat span').first().evaluate(contrast, '.stats-strip')).toBeGreaterThanOrEqual(4.5);
  await page.goto('/programs');
  expect(await page.locator('.af-mobile-nav a:not(.is-active) small').first().evaluate(contrast, '.af-mobile-nav')).toBeGreaterThanOrEqual(4.5);
});

test('exam fields fit their card around the form and sidebar breakpoints', async ({ page }) => {
  await page.goto('/app/forecast?program=sgu-2026-4588');
  const form = page.locator('.af-match-form');
  await expect(form.getByRole('combobox', { name: 'ПРОГРАММА', exact: true })).toHaveValue('sgu-2026-4588');
  for (const width of [650, 651, 690, 691, 930, 931]) {
    await page.setViewportSize({ width, height: 900 });
    const clipped = await form.evaluate(element => {
      const { left, right } = element.getBoundingClientRect();
      return [...element.querySelectorAll('input, select')].filter(field => {
        const bounds = field.getBoundingClientRect();
        return bounds.left < left - 1 || bounds.right > right + 1;
      }).length;
    });
    expect(clipped, `exam form at ${width}px`).toBe(0);
  }
});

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
          await expect(main.getByRole('status').filter({
            hasText: /Получаем сведения с сервера|Подтверждаем аккаунт на сервере|Перенаправляем на страницу входа/,
          })).toHaveCount(0);
          const control = routeControls[route]?.(main);
          if (control) await expect(control).toBeVisible();
          if (['/ege-analytics', '/app/forecast/example', '/app/states/empty', '/app/states/error', '/app/states/success'].includes(route))
            await expect(main.getByRole('heading', { name: 'Функция пока не подключена' })).toBeVisible();
          if (route.startsWith('/app/competitions/mtuci-se'))
            await expect(main.getByRole('heading', { name: 'Запись не найдена' })).toBeVisible();
          const geometry = await page.evaluate(async () => {
            await document.fonts.ready;
            const width = document.documentElement.clientWidth;
            const offenders = [...document.querySelectorAll('#root *')].filter(element => {
              const { right } = element.getBoundingClientRect();
              return right > width + 1 && getComputedStyle(element).position !== 'absolute';
            }).slice(0, 8).map(element => `${element.tagName}.${element.getAttribute('class') ?? ''}`);
            const clippedControls = [...document.querySelectorAll('main :is(a[href],button,input,select)')].filter(element => {
              const { width: size, left, right } = element.getBoundingClientRect();
              return size > 1 && (left < -1 || right > width + 1) && !element.closest('.af-table-scroll');
            }).map(element => element.getAttribute('aria-label') ?? element.textContent?.trim() ?? element.tagName);
            const clippedLandingTitles = [...document.querySelectorAll('.af-intro nav strong')].filter(heading => {
              const range = document.createRange();
              range.selectNodeContents(heading);
              return [...range.getClientRects()].some(rect => rect.right > heading.getBoundingClientRect().right + 1);
            }).map(heading => heading.textContent);
            return { width, scrollWidth: document.documentElement.scrollWidth, offenders, clippedControls, clippedLandingTitles };
          });
          await page.screenshot({ path: info.outputPath(`${slug(route)}.png`), fullPage: true });
          expect.soft(geometry.scrollWidth, `${route} — ${geometry.offenders.join(', ')}`).toBeLessThanOrEqual(geometry.width);
          expect.soft(geometry.clippedControls, route).toEqual([]);
          expect.soft(geometry.clippedLandingTitles, route).toEqual([]);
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

  await page.goto('/app/forecast?program=sgu-2026-4588');
  const program = page.getByRole('combobox', { name: 'ПРОГРАММА', exact: true });
  const published = program.locator('option[value="sgu-2026-4588"]');
  await expect(program).toHaveValue('sgu-2026-4588');
  await expect(page.locator('.af-match-program__name')).toHaveText((await published.textContent())!);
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

test('catalog stays usable during a slow request, network error and keyboard retry', async ({ page }, info) => {
  await page.setViewportSize(viewports[0]);
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const api = '**/api/v1/catalog/universities?*';
  await page.route(api, async route => { await gate; await route.abort(); });
  try {
    await page.goto('/universities');
    await expect(page.getByRole('status').filter({ hasText: 'Загрузка данных' })).toBeVisible();
    await page.screenshot({ path: info.outputPath('catalog-loading-320.png'), fullPage: true });
  } finally { release(); }
  const error = page.getByRole('alert');
  await expect(error).toContainText('Не удалось загрузить данные');
  await page.screenshot({ path: info.outputPath('catalog-offline-320.png'), fullPage: true });
  await page.unroute(api);
  await error.getByRole('button', { name: 'Повторить' }).press('Enter');
  const results = page.locator('.af-university-card');
  await expect(results.first()).toBeVisible();
  const search = page.getByLabel('НАЙТИ ВУЗ ИЛИ НАПРАВЛЕНИЕ');
  await search.fill('несуществующий университет для проверки пустой выдачи');
  await expect(page.getByRole('heading', { name: 'Ничего не нашлось' })).toBeVisible();
  await expect(results).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('catalog-empty-320.png'), fullPage: true });
  await search.fill('');
  await expect(results.first()).toBeVisible();
  await search.focus();
  await page.keyboard.press('Tab');
  await expect(page.getByLabel('РЕГИОН')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.getByLabel('СОРТИРОВКА')).toBeFocused();
});

test('opt-in demo and unavailable states fit the narrow viewport', async ({ page }, info) => {
  await page.setViewportSize(viewports[0]);
  const examples = ['/', '/ege-analytics', '/app/forecast/example', '/app/competitions/mtuci-se',
    '/app/competitions/mtuci-se/competitors', '/app/states/empty', '/app/states/error', '/app/states/success'];
  for (const route of examples) {
    await page.goto(`${route}?mode=demo`);
    await expect(page.getByText(/^Демонстрация интерфейса\.?$/)).toBeVisible();
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth), route).toBeLessThanOrEqual(320);
    await page.screenshot({ path: info.outputPath(`demo-${slug(route)}.png`), fullPage: true });
  }
});

for (const width of [390, 768, 1024, 1440]) test('compact program filters and results at ' + width, async ({ page }) => {
  await page.setViewportSize({ width, height: 844 });
  await page.goto('/programs');
  const first = page.locator('.af-discovery-result').first();
  await expect(first).toBeVisible();
  expect((await first.boundingBox())!.y).toBeLessThan(560);
  const toggle = page.getByRole('button', { name: 'Все фильтры' });
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await toggle.click();
  await page.getByLabel('ФОРМА ОБУЧЕНИЯ').selectOption('full-time');
  await page.getByRole('button', { name: 'Свернуть' }).click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(page.getByRole('button', { name: 'Убрать фильтр Очная' })).toBeVisible();
  await expect(page).toHaveURL(/studyForm=full-time/);
  await page.getByRole('button', { name: 'Сбросить фильтры' }).click();
  await expect(page).toHaveURL(/\/programs$/);
  await first.locator('summary').click();
  await expect(first.locator('details')).toHaveAttribute('open', '');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
