// Stufe 9c: Konto-Sicherung im Profil (375 px) – erstellen, herunterladen,
// wieder einspielen mit Vorschau; Einstellungen für Erinnerung.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext } from '@playwright/test';

async function api(ctx: APIRequestContext, method: string, path: string, data?: unknown) {
  const csrf = (await ctx.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const res = await ctx.fetch(`/api/v1${path}`, { method, data, headers: { 'X-CSRF-Token': csrf } });
  if (!res.ok()) throw new Error(`${method} ${path}: ${res.status()} ${await res.text()}`);
  return (await res.json()).data;
}

test('Sicherung erstellen, herunterladen und einspielen (375 px)', async ({ page }) => {
  test.setTimeout(240_000);
  const title = `E2E Sicherung ${Date.now()}`;
  const env = await api(page.request, 'POST', '/courses', { title });
  const l1 = env.course.lessons[0].id;
  await api(page.request, 'POST', `/courses/${env.course.id}/lessons/${l1}/blocks`, { type: 'math', data: { latex: 'x^2' } });

  await page.goto('/profil#sicherung');
  const card = page.locator('[data-hs="my-backups"]');
  await expect(card.getByRole('heading', { level: 2, name: 'Sicherung' })).toBeVisible();

  // Erinnerung einstellen
  await card.getByLabel('Per Mail an die Sicherung erinnern').check();
  await expect(card.getByLabel('Abstand')).toBeVisible();
  await card.getByLabel('Abstand').selectOption('30');
  await expect.poll(async () => (await api(page.request, 'GET', '/me/backups')).settings).toEqual({ mode: 'remind', intervalDays: 30 });
  await card.getByLabel('Nein').check();

  // Erstellen: Hintergrundjob (alle 15 s) baut die Datei
  await card.getByRole('button', { name: 'Sicherung erstellen' }).tap();
  await expect(card.getByTestId('backup-latest')).toContainText('wird erstellt');
  const download = card.getByRole('link', { name: 'Herunterladen' });
  // Auf einem langsamen Rechner braucht der Job mehrere Durchläufe.
  await expect(download).toBeVisible({ timeout: 150_000 });
  const [file] = await Promise.all([page.waitForEvent('download'), download.tap()]);
  expect(file.suggestedFilename()).toMatch(/^scormit-sicherung-\d{4}-\d{2}-\d{2}\.zip$/);
  const path = await file.path();

  // Einspielen: Vorschau, dann anlegen
  await card.getByTestId('backup-file').setInputFiles(path!);
  const preview = card.getByTestId('backup-preview');
  await expect(preview).toContainText(`${title} (importiert)`);
  await expect(preview).toContainText('Titel gibt es schon');
  await card.getByRole('button', { name: 'Jetzt einspielen' }).tap();
  await expect(card.getByRole('status').filter({ hasText: 'angelegt' })).toContainText(`${title} (importiert)`);

  const courses = await api(page.request, 'GET', '/courses');
  const titles = (courses.items ?? courses).map((c: { title: string }) => c.title);
  expect(titles).toContain(`${title} (importiert)`);

  const scroll = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(scroll).toBeLessThanOrEqual(0);
  const axe = await new AxeBuilder({ page }).include('[data-hs="my-backups"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(axe.violations.map((x) => `${x.id}: ${x.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([]);
});
