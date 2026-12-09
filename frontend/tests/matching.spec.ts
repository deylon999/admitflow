import { test, expect } from '@playwright/test';

const pageHeading = 'Какие направления подходят по твоим баллам?';

async function fillScores(page: import('@playwright/test').Page, math: string, informatics: string, russian: string) {
  await page.getByLabel('Балл: Математика (профильная)', { exact: true }).fill(math);
  await page.getByLabel('Балл: Информатика', { exact: true }).fill(informatics);
  await page.getByLabel('Балл: Русский язык', { exact: true }).fill(russian);
}

test('real EGE match returns eligibility, failure and unknown reasons without a percentage', async ({ page }) => {
  await page.goto('/app/forecast');
  await expect(page.getByRole('heading', { name: pageHeading })).toBeVisible();
  await expect(page.getByLabel('ПРОГРАММА')).toHaveValue('all');
  await expect(page.locator('.af-match-card')).toHaveCount(0);

  await fillScores(page, '40', '46', '40');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  await expect(page.locator('.af-match-card')).toHaveCount(2);
  await expect(page.locator('.af-match-card').first().locator('.af-pill')).toHaveText('Подходит');
  await expect(page.locator('.af-match-card').first()).toContainText('Баллы соответствуют всем опубликованным минимальным требованиям.');
  await expect(page.locator('.af-match-card').first().getByRole('link', { name: 'Документ вуза ↗' })).toHaveAttribute('href', /^https:\/\/www\.sgu\.ru\//);
  await expect(page.locator('.af-match-card').first().getByRole('link', { name: 'Открыть программу ↗' })).toHaveAttribute('href', /\/programs\/sgu-2026-/);
  await expect(page.locator('.af-main')).not.toContainText('74%');
  await expect(page.locator('.af-main')).not.toContainText('шанс поступить');

  await fillScores(page, '39', '46', '40');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  await expect(page.locator('.af-match-card').first().locator('.af-pill')).toHaveText('Не подходит');
  await expect(page.locator('.af-match-card').first()).toContainText('Математика (профильная): 39 баллов, минимум 40.');

  await fillScores(page, '40', '', '40');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  await expect(page.locator('.af-match-card').first().locator('.af-pill')).toHaveText('Недостаточно данных');
  await expect(page.locator('.af-match-card').first()).toContainText('Не указан балл: Информатика.');
});

test('unconfirmed rules stay unknown and never become an allowance', async ({ page }) => {
  const program = await (await page.request.get('/api/v1/catalog/programs/sgu-2026-4588')).json();
  const response = {
    modelVersion: 'exam-match-v1',
    year: 2026,
    items: [{
      program: { ...program, examRequirements: null },
      status: 'unknown',
      reasons: [{ code: 'rules_missing', message: 'Официальные требования ЕГЭ для этой программы и года не подтверждены. Это не означает допуск.', testPosition: null, subject: null, score: null, minScore: null }],
      tests: [],
    }],
    total: 1,
    assumptions: ['Проверка использует только опубликованные правила.'],
    disclaimer: 'Итоговое решение принимает приёмная комиссия.',
    officialResultAvailable: false,
  };
  await page.route('**/api/v1/catalog/match', route => route.fulfill({ json: response }));
  await page.goto('/app/forecast');
  await fillScores(page, '40', '46', '40');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  await expect(page.locator('.af-match-card')).toHaveCount(1);
  await expect(page.locator('.af-match-card').locator('.af-pill')).toHaveText('Недостаточно данных');
  await expect(page.locator('.af-match-card')).toContainText('Это не означает допуск.');
  await expect(page.locator('.af-match-card')).not.toContainText('Подходит');
  await expect(page.locator('.af-match-card')).toContainText('Официальные требования ЕГЭ для этой программы и года не подтверждены.');
});

test('an eligible response without reviewed rules is rejected, not shown as admission', async ({ page }) => {
  const program = await (await page.request.get('/api/v1/catalog/programs/sgu-2026-4588')).json();
  const response = {
    modelVersion: 'exam-match-v1',
    year: 2026,
    items: [{
      program: { ...program, examRequirements: null },
      status: 'eligible',
      reasons: [{ code: 'meets_requirements', message: 'Fake allowance', testPosition: null, subject: null, score: null, minScore: null }],
      tests: [],
    }],
    total: 1,
    assumptions: [],
    disclaimer: 'Итоговое решение принимает приёмная комиссия.',
    officialResultAvailable: false,
  };
  await page.route('**/api/v1/catalog/match', route => route.fulfill({ json: response }));
  await page.goto('/app/forecast');
  await fillScores(page, '40', '46', '40');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  await expect(page.getByRole('alert')).toContainText('Не удалось проверить');
  await expect(page.locator('.af-match-card')).toHaveCount(0);
});

test('score validation is explicit and does not submit an invalid request', async ({ page }) => {
  let requests = 0;
  await page.route('**/api/v1/catalog/match', route => { requests++; return route.fulfill({ status: 500, json: {} }); });
  await page.goto('/app/forecast');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  await expect(page.getByRole('alert')).toHaveText('Укажите хотя бы один балл.');
  expect(requests).toBe(0);
  await fillScores(page, '101', '46', '40');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  await expect(page.getByRole('alert')).toHaveText('Баллы должны быть целыми числами от 0 до 100.');
  expect(requests).toBe(0);
});

test('program detail offers a deep link that preselects the programme', async ({ page }) => {
  await page.goto('/programs/sgu-2026-4588');
  await page.getByRole('link', { name: 'Проверить мои баллы ↗' }).click();
  await expect(page).toHaveURL(/\/app\/forecast\?program=sgu-2026-4588$/);
  await expect(page.getByRole('heading', { name: pageHeading })).toBeVisible();
  await expect(page.getByLabel('ПРОГРАММА')).toHaveValue('sgu-2026-4588');
});

test('a deep link uses the programme detail API when the catalogue page omits it', async ({ page }) => {
  await page.route('**/api/v1/catalog/programs?limit=50', async route => {
    const url = new URL(route.request().url());
    url.searchParams.set('q', 'fixture-no-matching-programme');
    await route.fulfill({ response: await route.fetch({ url: url.href }) });
  });
  await page.goto('/app/forecast?program=sgu-2026-4588');
  await expect(page.getByLabel('ПРОГРАММА')).toHaveValue('sgu-2026-4588');
  await fillScores(page, '40', '46', '40');
  const submitted = page.waitForRequest(item => new URL(item.url()).pathname === '/api/v1/catalog/match');
  await page.getByRole('button', { name: 'Проверить допуск' }).click();
  expect((await submitted).postDataJSON().programIds).toEqual(['sgu-2026-4588']);
  await expect(page.locator('.af-match-card')).toHaveCount(1);
});

test('missing programme in a deep link is never silently replaced by all programmes', async ({ page }) => {
  await page.goto('/app/forecast?program=fixture-missing-programme');
  await expect(page.getByRole('heading', { name: 'Запись не найдена' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Проверить допуск' })).toHaveCount(0);
});
