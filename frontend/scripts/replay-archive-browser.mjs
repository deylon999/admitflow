import assert from 'node:assert/strict';
import { chromium } from '@playwright/test';
import { preview } from 'vite';

const api = 'http://127.0.0.1:55303';
const origin = 'http://127.0.0.1:55301';
const server = await preview({
    configFile: false,
    preview: { host: '127.0.0.1', port: 55301, strictPort: true, proxy: { '/api': { target: api } } },
});

let browser;
try {
    browser = await chromium.launch();
    const page = await browser.newPage({ locale: 'ru-RU' });
    const archiveId = 'sgu-2026-4576';
    const officialUrl = 'https://www.sgu.ru/svodka/4576';

    await page.goto(origin + '/universities/sgu-saratov');
    await page.locator(`a[href="/programs/${archiveId}"]`).first().click();
    assert.ok(page.url().endsWith('/programs/' + archiveId));
    await page.locator(`a[href="${officialUrl}"]`).waitFor();

    await page.goto(origin + '/app/competitions');
    await page.locator(`a[href="/app/competitions/${archiveId}"]`).first().click();
    await page.locator('.af-competition-table tbody tr').first().waitFor();
    await page.locator(`a[href="${officialUrl}"]`).waitFor();
    assert.equal(await page.locator('.af-competition-table tbody tr').count(), 50);

    const response = await page.request.get(origin + '/api/v1/competitions/' + archiveId);
    assert.equal(response.status(), 200);
    const group = await response.json();
    assert.equal(group.snapshot.rowCount, 453);
    assert.equal(group.snapshot.seats, 24);
    assert.equal(group.snapshot.kind, 'archive');
    assert.equal(group.snapshot.sourceUpdatedAt, null);
    assert.equal(group.history.length, 1);
    assert.equal(group.history[0].sourceUpdatedAt, null);
    assert.equal(group.history[0].published, true);
    console.log(JSON.stringify({ archiveId, verifiedRows: group.snapshot.rowCount, history: group.history.length }));
} finally {
    await browser?.close();
    server.httpServer.closeAllConnections();
    await new Promise(resolve => server.httpServer.close(resolve));
}
