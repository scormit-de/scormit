// Stufe 9a: Video mit Untertiteln, Formel-Block und $…$ im Text – im Editor
// (375 px) anlegen, in der Vorschau abspielen, axe ohne Befund.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const CLIP = readFileSync(join(here, 'clip.mp4'));
const VTT = Buffer.from('WEBVTT\n\n00:00.000 --> 00:01.500\nHallo Klasse\n');

async function api(ctx: APIRequestContext, method: string, path: string, data?: unknown) {
  const csrf = (await ctx.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const res = await ctx.fetch(`/api/v1${path}`, { method, data, headers: { 'X-CSRF-Token': csrf } });
  if (!res.ok()) throw new Error(`${method} ${path}: ${res.status()} ${await res.text()}`);
  return (await res.json()).data;
}

test('Video, Formel und $…$ im Editor anlegen und in der Vorschau abspielen (375 px)', async ({ page }) => {
  const env = await api(page.request, 'POST', '/courses', { title: 'E2E Medien und Formeln' });
  const id: string = env.course.id;
  await page.goto(`/editor/kurs/${id}`);

  // Video hochladen: Wahl mit Erklärung, Original behalten
  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Video oder Audio' }).tap();
  const add = page.getByTestId('new-media-sheet');
  await add.getByTestId('media-file').setInputFiles({ name: 'versuch.mp4', mimeType: 'video/mp4', buffer: CLIP });
  const choice = add.getByTestId('media-choice');
  await expect(choice).toContainText('versuch.mp4');
  await expect(choice.getByLabel(/Original behalten/)).toBeChecked();
  await expect(choice).toContainText('Umwandeln');
  await choice.getByRole('button', { name: 'Hochladen' }).tap();

  let sheet = page.getByTestId('block-sheet');
  await sheet.getByLabel(/^Titel/).fill('Versuch: Testbild');
  await sheet.getByTestId('vtt-file').setInputFiles({ name: 'de.vtt', mimeType: 'text/vtt', buffer: VTT });
  await expect(sheet.getByLabel('Bezeichnung')).toHaveValue('Deutsch');
  await sheet.getByLabel('Transkript').fill('Ein Testbild mit Ton. Die Fläche ist $A = a^2$.');
  await expect(sheet.locator('.katex').first()).toBeVisible();
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();
  await expect(page.getByTestId('block-row').first()).toContainText('Versuch: Testbild');

  // Formel-Block mit Fehler und Vorschau
  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Formel' }).tap();
  sheet = page.getByTestId('block-sheet');
  const field = sheet.getByLabel('Formel', { exact: true });
  await field.fill('\\frac{1}{');
  await expect(sheet.getByRole('alert').first()).toContainText('Formel-Fehler');
  await field.fill('\\frac{1}{2} + \\sqrt{x}');
  await expect(sheet.locator('.sc-math-preview .katex-display')).toBeVisible();
  await sheet.getByLabel(/Sprechtext/).fill('ein halb plus Wurzel x');
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();

  // Text mit Formel über den Knopf
  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Text', exact: true }).tap();
  sheet = page.getByTestId('block-sheet');
  await sheet.locator('.ProseMirror').tap();
  await page.keyboard.type('Es gilt ');
  await sheet.getByRole('button', { name: 'Formel einfügen' }).tap();
  await sheet.locator('#sc-inline-tex').fill('E = mc^2');
  await sheet.getByRole('button', { name: 'Einfügen', exact: true }).tap();
  await expect(sheet.getByText('Formeln im Text:')).toBeVisible();
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();

  const course = (await api(page.request, 'GET', `/courses/${id}`)).course;
  const [media, math, text] = course.lessons[0].blocks;
  expect(media.data).toMatchObject({ kind: 'video', title: 'Versuch: Testbild', tracks: [{ lang: 'de', label: 'Deutsch' }] });
  expect(math.data).toEqual({ latex: '\\frac{1}{2} + \\sqrt{x}', alt: 'ein halb plus Wurzel x' });
  expect(JSON.stringify(text.data)).toContain('$E = mc^2$');

  // Vorschau: Video spielt mit Untertitelspur, KaTeX setzt Formeln
  const { url } = await api(page.request, 'POST', `/courses/${id}/preview`, { runtime: 'scorm2004' });
  await page.goto(url);
  const video = page.locator('video');
  await expect(video).toHaveAttribute('aria-label', 'Versuch: Testbild');
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThan(0);
  expect(await video.evaluate((v: HTMLVideoElement) => v.duration)).toBeGreaterThan(1);
  expect(await video.evaluate((v: HTMLVideoElement) => v.textTracks[0]?.language)).toBe('de');
  await expect(page.locator('.sc-math-display .katex')).toBeVisible();
  await expect(page.locator('.sc-math-block .sc-sr-only')).toHaveText('ein halb plus Wurzel x');
  await expect(page.locator('.sc-text .katex')).toBeVisible();

  // Video zählt erst nach dem Abspielen bzw. Transkript als erledigt
  const progress = page.getByRole('progressbar', { name: 'Fortschritt im Kurs' });
  await expect(progress).not.toHaveAttribute('aria-valuenow', '100');
  await page.getByText('Transkript', { exact: true }).tap();
  await expect(progress).toHaveAttribute('aria-valuenow', '100');

  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(', ')}`)).toEqual([]);
});
