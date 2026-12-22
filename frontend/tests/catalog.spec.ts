import { compactTitle, displayText, seatText } from '../src/catalog/display';
import { test, expect } from '@playwright/test';
import { mkdir, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { evidenceDirectory } from './routes';
import fashion from '../../docs/sources/program-catalog/response-proposal.json' with { type: 'json' };

const university = '/universities/sgu-saratov';
const program = '/programs/sgu-2026-4588';

test('published admissions programme can be found and opened without a contest', async ({ page }) => {
  const rehearsal = process.env.CATALOG_REAL_REHEARSAL === '1';
  if (!rehearsal) {
    // The regular CI runtime keeps its original archive-only seed. The same
    // browser assertions can run against the real PostgreSQL import rehearsal.
    await page.route('**/api/v1/catalog/programs?**', async route => {
      const params = new URL(route.request().url()).searchParams;
      const found = (!params.get('q') || params.get('q') === 'Мода') && params.get('year') === '2027';
      await route.fulfill({ json: { items: found ? [fashion] : [], total: found ? 1 : 0, nextOffset: null, years: [2027], subjects: [] } });
    });
    await page.route(`**/api/v1/catalog/programs/${fashion.id}`, route => route.fulfill({ json: fashion }));
  }
  await page.goto('/programs?year=2027&universityId=miccedu-1766');
  await page.getByPlaceholder('Поиск по названию или коду').fill('Мода');
  await expect(page.getByLabel('ГОД ПОСТУПЛЕНИЯ')).toHaveValue('2027');
  await expect(page.locator('.af-program-card')).toHaveCount(1);
  const card = page.locator('.af-program-card');
  await expect(card).toContainText('Нет данных');
  await expect(card).not.toContainText(/0 мест|Бюджет|Платное|Очная/);
  await card.getByRole('link', { name: 'Мода', exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/programs/${fashion.id}$`));
  await expect(page.getByRole('heading', { name: 'Мода', exact: true })).toBeVisible();
  for (const label of ['Мест', 'Форма обучения']) {
    await expect(page.locator('.af-info-row').filter({ hasText: new RegExp(`^${label}`) })).toContainText('Нет данных');
  }
  await expect(page.locator('.af-info-row').filter({ hasText: /^Конкурс/ })).toHaveCount(0);
  await expect(page.locator('.af-info-row').filter({ hasText: 'Приёмная кампания' }).locator('b')).toHaveText('2027');
  await expect(page.locator('.af-catalog-source')).toContainText('Документ о приёме');
  await expect(page.getByRole('link', { name: 'Источник ↗' })).toHaveAttribute('href', fashion.provenance.url);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Мода', exact: true })).toBeVisible();
  if (rehearsal) {
    await page.getByRole('link', { name: 'Университет ↗', exact: true }).click();
    await expect(page).toHaveURL(/\/universities\/miccedu-1766$/);
    await expect(page.locator('.af-program-card')).toHaveCount(3);
    await expect(page.locator('.af-program-card').getByRole('link', { name: 'Мода', exact: true })).toBeVisible();
    await expect(page.locator('.af-program-card').getByRole('link', { name: 'Девелопмент и городское планирование', exact: true })).toBeVisible();
    await page.goto('/universities?q=22.03.02');
    await expect(page.locator('.af-program-card')).toHaveCount(1);
    await page.locator('.af-program-card h3 a').click();
    await expect(page).toHaveURL(/\/universities\/miccedu-169$/);
    await page.getByRole('link', { name: 'Производство и сбыт металлопродукции', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Производство и сбыт металлопродукции', exact: true })).toBeVisible();
    await expect(page.locator('.af-info-row').filter({ hasText: /^Форма обучения/ })).toContainText('Очная');
    await expect(page.locator('.af-info-row').filter({ hasText: /^Мест/ })).toContainText('Нет данных');
    await expect(page.getByRole('link', { name: 'Источник ↗' })).toHaveAttribute('href', /^https:\/\/www\.nntu\.ru\/.*\.pdf\?/);
  }
});

for (const width of [390, 1440]) {
  test(`real catalog journey, stable IDs and reload at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
    const institution = await (await page.request.get('/api/v1/catalog/universities/sgu-saratov')).json();
    await page.goto('/universities?q=СГУ+Чернышевского');
    await expect(page.locator('.af-program-card')).toHaveCount(1);
    await page.locator('.af-program-card h3 a').click();
    await expect(page).toHaveURL(new RegExp(`${university}$`));
    await expect(page.locator('.af-profile-hero h1')).toHaveText(institution.displayName);
    await expect(page.locator('.af-profile-hero p').first()).toHaveText(institution.legalName);
    await expect(page.locator('.af-program-card')).toHaveCount(2);
    await page.locator(`a[href="${program}"]`).first().click();
    await expect(page).toHaveURL(new RegExp(`${program}$`));
    await expect(page.locator('.af-page-heading h1')).toContainText('Программная инженерия');
    await expect(page.locator('.af-info-row').filter({ hasText: 'Бюджетных мест' })).toContainText('16');
    await expect(page.locator('.af-info-row').filter({ hasText: 'Приёмная кампания' })).toContainText('2026');
    await expect(page.getByText(/Нет данных об историческом проходном балле/)).toBeVisible();
    const listSource = page.locator('.af-catalog-source').filter({ hasText: 'Источник ↗' });
    await expect(listSource.locator('a')).toHaveAttribute('href', 'https://www.sgu.ru/svodka/4588');
    await expect(listSource).toContainText('03.11.2026');
    // KAN-219: entrance tests from the university's document; an inconsistent minimum stays unconfirmed.
    const exams = page.locator('.af-card-grid-3 .af-surface');
    await expect(exams).toHaveCount(3);
    await expect(exams.nth(0)).toContainText('Математика (профильная)');
    await expect(exams.nth(0)).toContainText('от 40');
    await expect(exams.nth(1)).toContainText('НА ВЫБОР');
    await expect(exams.nth(1).locator('.af-info-row').filter({ hasText: 'Информатика' })).toContainText('от 46');
    await expect(exams.nth(1).locator('.af-info-row').filter({ hasText: 'Физика' })).toContainText('минимум не подтверждён');
    await expect(exams.nth(2)).toContainText('Русский язык');
    const examSource = page.locator('.af-catalog-source').filter({ hasText: 'Документ вуза' });
    await expect(examSource).toContainText('08.06.2026');
    await expect(examSource.locator('a').first()).toHaveAttribute('href', /^https:\/\/www\.sgu\.ru\/sites\/default\/files\/page\/files\/perechen-/);
    await expect(page.locator('.af-main')).toContainText('Минимальный балл по физике указан в документе по-разному');
    await expect(page.locator('.af-main')).not.toContainText('74%');
    await page.reload();
    await expect(page.locator('.af-info-row').filter({ hasText: 'Бюджетных мест' })).toContainText('16');
    await page.getByRole('link', { name: 'Университет ↗', exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`${university}$`));
    await page.getByRole('link', { name: 'Программы университета', exact: false }).click();
    await expect(page).toHaveURL(/programs\?universityId=sgu-saratov$/);
    await expect(page.locator('.af-program-card')).toHaveCount(2);
    if (width === 1440) await expect(page.locator('.af-sidebar')).toBeVisible();
    else await expect(page.locator('.af-mobile-nav')).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test('real search, region, sorting, pages and browser history', async ({ page }) => {
  const institution = await (await page.request.get('/api/v1/catalog/universities/sgu-saratov')).json();
  await page.goto('/universities');
  await expect(page.locator('.af-program-card')).toHaveCount(12);
  const first = await page.locator('.af-program-card h3').allTextContents();
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  await expect(page).toHaveURL(/offset=12/);
  await expect(page.locator('.af-program-card')).toHaveCount(12);
  await expect.poll(()=>page.locator('.af-program-card h3').allTextContents()).not.toEqual(first);
  await page.goBack();
  await expect(page.locator('.af-program-card h3').first()).toHaveText(first[0]);
  await page.getByLabel('СОРТИРОВКА').selectOption('name-desc');
  await expect(page.locator('.af-program-card h3').first()).not.toHaveText(first[0]);
  await page.getByLabel('РЕГИОН', { exact: true }).selectOption('Саратовская область');
  await expect(page.locator('.af-program-card').first()).toContainText('Саратовская область');
  await page.locator('.af-search-panel input').fill('Программная');
  await expect(page.locator('.af-program-card')).toHaveCount(1);
  await expect(page.locator('.af-program-card h3')).toHaveText(institution.displayName);
  await expect(page.locator('.af-program-card h3 a')).toHaveAttribute('href', university);
  await page.locator('.af-search-panel input').fill('no-such-university');
  await expect(page.locator('.af-empty')).toContainText('Ничего не нашлось');
});

test('program code search, campaign isolation and unsupported subject', async ({ page }) => {
  await page.goto('/programs');
  await expect(page.locator('.af-program-card')).toHaveCount(2);
  await page.getByPlaceholder('Поиск по названию или коду').fill('09.03.04');
  await expect(page.locator('.af-program-card')).toHaveCount(1);
  await expect(page.locator('.af-program-card')).toContainText('16 мест');
  await page.getByLabel('ГОД ПОСТУПЛЕНИЯ').selectOption('2026');
  await expect(page.locator('.af-program-card')).toHaveCount(1);
  await page.goto('/programs?year=2027');
  await expect(page.locator('.af-empty')).toContainText('Ничего не нашлось');
  await expect(page.getByLabel('ГОД ПОСТУПЛЕНИЯ')).toHaveValue('2027');
  await page.goto(university + '?year=2027');
  await expect(page.locator('.af-empty')).toContainText('Нет данных');
  await page.goto('/programs?subject=Информатика');
  await expect(page.locator('.af-program-card h3 a')).toHaveCount(2);
  await expect(page.locator('a[href="/programs/sgu-2026-4588"]').first()).toBeVisible();
  await expect(page.locator('a[href="/programs/sgu-2026-4576"]').first()).toBeVisible();
  const directory = await page.request.get('/api/v1/catalog/universities?limit=12');
  const emptyUniversity = (await directory.json()).items.find((item: { knownProgramCount: number }) => item.knownProgramCount === 0);
  expect(emptyUniversity).toBeTruthy();
  await page.goto(`/universities/${emptyUniversity.id}`);
  await expect(page.locator('.af-profile-hero h1')).toBeVisible();
  await expect(page.locator('.af-empty')).toContainText('Нет данных');
  await expect(page.locator('.af-program-card')).toHaveCount(0);
});

test('loading, real HTTP errors, retry and detail 404', async ({ page }) => {
  let fail = true;
  await page.route('**/api/v1/catalog/programs?**', async route => {
    if (fail) await route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"temporary"}' });
    else await route.continue();
  });
  await page.goto('/programs');
  await expect(page.getByRole('alert')).toContainText('Не удалось загрузить данные');
  await expect(page.locator('.af-program-card')).toHaveCount(0);
  fail = false;
  await page.getByRole('button', { name: 'Повторить', exact: true }).click();
  await expect(page.locator('.af-program-card')).toHaveCount(2);
  await page.goto('/programs/unknown-id');
  await expect(page.getByRole('alert')).toContainText('Запись не найдена');
  await expect(page.locator('.af-spotlight')).toHaveCount(0);
});

test('a late response cannot replace the current search', async ({ page }) => {
  let release: () => void = () => {};
  const blocked = new Promise<void>(resolve => { release = resolve; });
  await page.route('**/api/v1/catalog/programs?**', async route => {
    if (new URL(route.request().url()).searchParams.get('q') === 'old') {
      await blocked;
      try { await route.continue(); } catch { /* superseded request was aborted */ }
    } else await route.continue();
  });
  await page.goto('/programs');
  await expect(page.locator('.af-program-card')).toHaveCount(2);
  const oldRequest = page.waitForRequest(request => request.url().includes('q=old'));
  await page.getByPlaceholder('Поиск по названию или коду').fill('old');
  await oldRequest;
  await expect(page.getByRole('status')).toContainText('Загрузка данных');
  await page.getByPlaceholder('Поиск по названию или коду').fill('09.03.04');
  await expect(page.locator('.af-program-card')).toHaveCount(1);
  release();
  await expect(page.locator('.af-program-card')).toContainText('Программная инженерия');
});

type RawExams = { tests: { position: number; options: { minScore: number | null }[] }[]; benefits: unknown; chance?: number };
for (const [name, damage] of [
  ['score above 100', (e: RawExams) => { e.tests[0].options[0].minScore = 140; }],
  ['gap in numbering', (e: RawExams) => { e.tests[1].position = 3; }],
  ['unexpected field', (e: RawExams) => { e.chance = 0.7; }],
  ['benefits claimed', (e: RawExams) => { e.benefits = []; }],
] as const) {
  test(`damaged exam requirements are an error, never shown: ${name}`, async ({ page }) => {
    await page.route('**/api/v1/catalog/programs/sgu-2026-4588', async route => {
      const response = await route.fetch();
      const body = await response.json();
      damage(body.examRequirements);
      await route.fulfill({ response, json: body });
    });
    await page.goto(program);
    await expect(page.getByRole('alert')).toContainText('Не удалось загрузить данные');
    await expect(page.locator('.af-main')).not.toContainText('Математика (профильная)');
  });
}

test('an HTML fallback is an error, never demo catalog data', async ({ page }) => {
  await page.route('**/api/v1/catalog/universities?**', route => route.fulfill({ status: 200, contentType: 'text/html', body: '<div id="root"></div>' }));
  await page.goto('/universities');
  await expect(page.getByRole('alert')).toContainText('Не удалось загрузить данные');
  await expect(page.locator('.af-program-card')).toHaveCount(0);
});

for (const width of [390, 768, 1024, 1280, 1440]) {
  for (const [name, path] of [['universities', '/universities'], ['university', university], ['programs', '/programs'], ['program', program]]) {
    test(`catalog screenshot ${name} ${width}`, async ({ page }, info) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(path);
      await expect(page.locator('.af-program-card, .af-catalog-detail h1').first()).toBeVisible();
      await expect(page.getByRole('status')).toHaveCount(0);
      await page.evaluate(() => document.fonts.ready);
      expect(await page.evaluate(() => Math.max(0, document.documentElement.scrollWidth - innerWidth))).toBe(0);
      const directory = resolve(evidenceDirectory, String(width));
      await mkdir(directory, { recursive: true });
      const actual = await page.screenshot({ path: resolve(directory, `${name}.png`), fullPage: true, animations: 'disabled' });
      if (process.env.QA_BASELINE_REF) {
        const reference = execFileSync('git', ['cat-file', 'blob', `${process.env.QA_BASELINE_REF}:docs/evidence/catalog-vertical-slice/${width}/${name}.png`]);
        const snapshot = `catalog-${width}-${name}.png`;
        const baseline = info.snapshotPath(snapshot);
        await mkdir(resolve(baseline, '..'), { recursive: true });
        await writeFile(baseline, reference);
        expect(actual).toMatchSnapshot(snapshot, { threshold: 0, maxDiffPixels: 0 });
        const metrics = resolve('test-results/catalog-metrics');
        await mkdir(metrics, { recursive: true });
        await writeFile(resolve(metrics, `${width}-${name}.json`), JSON.stringify({ name, width, baselineRef: process.env.QA_BASELINE_REF, pixelDiff: 0 }));
      }
    });
  }
}

test('accreditation register: active status, source date and register-only organisations', async ({ page, request }) => {
  await page.goto('/universities/sgu-saratov');
  const block = page.locator('.af-accreditation');
  await expect(block).toContainText('Государственная аккредитация');
  await expect(block.locator('.af-info-row').filter({ hasText: 'Статус в реестре' })).toContainText('Действует');
  await expect(block.locator('a')).toHaveAttribute('href', 'https://isga.obrnadzor.gov.ru/accredreestr/opendata/');
  await expect(block).toContainText('10.11.2026');
  const found = await (await request.get('/api/v1/catalog/universities?q=СКОЛКОВО')).json();
  const only = found.items.find((item: { provenance: { kind: string } }) => item.provenance.kind === 'accreditation');
  expect(only).toBeTruthy();
  await page.goto(`/universities/${only.id}`);
  await expect(page.locator('.af-catalog-source').first()).toContainText('Реестр аккредитации Рособрнадзора');
  await expect(page.locator('.af-accreditation .af-info-row').filter({ hasText: 'ОГРН' })).toContainText(only.accreditation.ogrn);
  await expect(page.locator('.af-program-card')).toHaveCount(0);
});

test('national coverage dashboard keeps layers apart and exports the report', async ({ page }) => {
  await page.goto('/app/coverage');
  const layers = page.locator('.af-coverage-layer');
  await expect(layers).toHaveCount(4);
  await expect(layers.nth(0)).toContainText('86,0%');
  await expect(layers.nth(0)).toContainText('675 из 785');
  await expect(layers.nth(0)).toContainText('Порог достигнут');
  await expect(layers.nth(1)).toContainText('Ниже порога');
  await expect(layers.nth(2)).toContainText('1 из 785');
  await expect(layers.nth(2)).toContainText('Ниже порога');
  await expect(page.locator('.af-coverage-denominator')).toContainText('10.11.2026');
  const programmes = page.locator('.af-coverage-programmes');
  await expect(programmes).toContainText('Программы: кампания 2026');
  await expect(programmes).toContainText('1 из 785 головных вузов');
  await expect(programmes).toContainText('не хватает 470');
  await expect(programmes).toContainText('Ниже порога');
  await expect(programmes.locator('.af-coverage-programmes__levels tbody tr')).toHaveCount(2);
  await expect(programmes.locator('.af-coverage-programmes__levels tbody tr').first()).toContainText('Бакалавриат');
  await expect(programmes).toContainText('Более ранних проверенных кампаний нет.');
  await expect(programmes).toContainText('Более поздних проверенных кампаний нет.');
  await expect(page.locator('.af-coverage-regions tbody tr')).toHaveCount(15);
  await page.getByRole('button', { name: /Все регионы/ }).click();
  await expect.poll(() => page.locator('.af-coverage-regions tbody tr').count()).toBeGreaterThan(15);
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Скачать отчёт JSON' }).click();
  const file = await download;
  const body = JSON.parse(await (await import('node:fs/promises')).readFile(await file.path(), 'utf8'));
  expect(body.denominator.total).toBe(785);
  expect(body.inputs.checksum).toMatch(/^[a-f0-9]{64}$/);
  await page.goto('/app/sources');
  await page.getByRole('link', { name: 'Покрытие вузов России ↗' }).click();
  await expect(page).toHaveURL(/\/app\/coverage$/);
});

test('catalog display preserves zero and removes import placeholders without losing codes or profiles', () => {
  expect(displayText(' NULL ')).toBe('');
  expect(displayText('Не указано')).toBe('');
  expect(displayText('internal-id', 'internal-id')).toBe('');
  expect(compactTitle('Авиастроение — 24.03.04 Авиастроение (Профиль)')).toBe('24.03.04 Авиастроение (Профиль)');
  expect(compactTitle('01.03.02 Математика — 02.03.01 Математика и информатика')).toBe('01.03.02 Математика — 02.03.01 Математика и информатика');
  expect([null, 0, 1, 24].map(seatText)).toEqual(['Нет данных', '0 мест', '1 место', '24 места']);
});
