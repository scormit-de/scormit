// Kursmenü: Kurs kopieren (jedes Mitglied), Kurs löschen (nur Besitzer:in) und Papierkorb – wie die API.
import { expect, test, type APIRequestContext } from '@playwright/test';
import { TEACHER_EMAIL } from './global-setup';

async function api(ctx: APIRequestContext, method: string, path: string, data?: unknown) {
  const state = await ctx.storageState();
  const csrf = state.cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const res = await ctx.fetch(`/api/v1${path}`, { method, data, headers: { 'X-CSRF-Token': csrf } });
  if (!res.ok()) throw new Error(`${method} ${path}: ${res.status()} ${await res.text()}`);
  return res.status() === 204 ? null : (await res.json()).data;
}

test('Kurs kopieren und löschen über das Kursmenü', async ({ page }) => {
  const title = `Verwalten ${Date.now()}`;
  const env = await api(page.request, 'POST', '/courses', { title });
  await page.goto(`/editor/kurs/${env.course.id}`);
  await expect(page.getByTestId('course-title')).toHaveText(title);

  await page.getByRole('button', { name: 'Kursmenü' }).tap();
  await page.getByTestId('course-duplicate').tap();
  await expect(page.getByTestId('course-title')).toHaveText(`Kopie von ${title}`);
  expect(page.url()).not.toContain(env.course.id);

  await page.getByRole('button', { name: 'Kursmenü' }).tap();
  page.once('dialog', (d) => d.accept());
  await page.getByTestId('course-delete').tap();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole('heading', { name: 'Meine Kurse' })).toBeVisible();
  await expect(page.getByTestId('course-row').filter({ hasText: `Kopie von ${title}` })).toHaveCount(0);
  await expect(page.getByTestId('course-row').filter({ hasText: title })).toHaveCount(1);

  // Papierkorb: die gelöschte Kopie liegt dort und lässt sich zurückholen.
  await page.getByTestId('trash-open').tap();
  const row = page.getByTestId('trash-row').filter({ hasText: `Kopie von ${title}` });
  await expect(row).toContainText('endgültig gelöscht ab');
  await row.getByRole('button', { name: 'Wiederherstellen' }).tap();
  await expect(page.getByTestId('course-row').filter({ hasText: `Kopie von ${title}` })).toHaveCount(1);
  await expect(page.getByTestId('trash-row').filter({ hasText: `Kopie von ${title}` })).toHaveCount(0);
});

test('Nur Besitzer:innen sehen „Kurs löschen“', async ({ page, browser }) => {
  const env = await api(page.request, 'POST', '/courses', { title: `Geteilt ${Date.now()}` });
  await api(page.request, 'POST', `/courses/${env.course.id}/members`, { email: TEACHER_EMAIL, role: 'editor' });
  const ctx = await browser.newContext({
    storageState: 'e2e/.auth/teacher.json', viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true,
  });
  const other = await ctx.newPage();
  await other.goto(`/editor/kurs/${env.course.id}`);
  await other.getByRole('button', { name: 'Kursmenü' }).tap();
  await expect(other.getByTestId('course-duplicate')).toBeVisible();
  await expect(other.getByTestId('course-delete')).toHaveCount(0);
  await ctx.close();
});
