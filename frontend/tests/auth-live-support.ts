import { expect, type Page } from '@playwright/test';
import { readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

export const password = 'a safe isolated original phrase';
export function clock(seconds: number) {
    const file = join(process.env.AUTH_TEST_DIRECTORY!, 'clock.json');
    writeFileSync(file + '.next', String(seconds)); renameSync(file + '.next', file);
}
export function token(email: string, purpose: string): string {
    const rows: { email: string; purpose: string; token: string | null }[] = readFileSync(join(process.env.AUTH_TEST_DIRECTORY!, 'mailbox.jsonl'), 'utf8').trim().split('\n').filter(Boolean).map(line => JSON.parse(line));
    const found = rows.filter(row => row.email === email && row.purpose === purpose && row.token).at(-1);
    if (!found?.token) throw Error('Expected test mail was not delivered.');
    return found.token;
}
export async function openEmailAction(page: Page, purpose: 'verify' | 'reset', value: string) {
    try { await page.goto(`/auth/${purpose}#token=${value}`); }
    catch { throw Error('Email action navigation failed.'); }
}
export async function submitLogin(page: Page, email: string, secret = password) {
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(secret);
    await page.getByRole('button', { name: 'Войти ↗', exact: true }).click();
}
export async function login(page: Page, email: string, secret = password) {
    await page.goto('/auth/login');
    await submitLogin(page, email, secret);
    await expect(page.getByRole('heading', { name: 'Мой аккаунт', exact: true })).toBeVisible();
}
export async function register(page: Page, email: string) {
    await page.goto('/auth/register');
    await page.getByLabel('EMAIL', { exact: true }).fill(email);
    await page.getByLabel('ПАРОЛЬ', { exact: true }).fill(password);
    await page.getByLabel('ПОДТВЕРЖДЕНИЕ ПАРОЛЯ').fill(password);
    await page.getByRole('button', { name: 'Создать аккаунт ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Запрос принят');
    await openEmailAction(page, 'verify', token(email, 'verify'));
    await expect.poll(() => new URL(page.url()).hash.length).toBe(0);
    await page.getByRole('button', { name: 'Подтвердить email ↗' }).click();
    await expect(page.getByRole('status')).toContainText('Теперь можно войти');
}
