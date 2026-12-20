// Stufe 3: Player im Browser – Testlaufzeit (scorm-again) in der Vorschau, Sandbox,
// Barrierefreiheit (axe), Tastatur, Offline-HTML über file://.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { inflateRawSync } from 'node:zlib';

const text = (t: string) => ({ doc: { type: 'doc', content: [
  { type: 'heading', attrs: { level: 2 }, content: [{ type: 'text', text: `Abschnitt ${t}` }] },
  { type: 'paragraph', content: [{ type: 'text', text: `Inhalt ${t}. ` }, { type: 'text', text: 'Mehr dazu', marks: [{ type: 'link', attrs: { href: 'https://example.org' } }] }] },
] } });

async function api(ctx: APIRequestContext, method: string, path: string, data?: unknown) {
  const csrf = (await ctx.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const res = await ctx.fetch(`/api/v1${path}`, { method, data, headers: { 'X-CSRF-Token': csrf } });
  if (!res.ok()) throw new Error(`${method} ${path}: ${res.status()} ${await res.text()}`);
  return (await res.json()).data;
}

/** Kurs mit zwei Lektionen, Bild und Freischalt-Sperre. */
async function sampleCourse(page: Page, title: string) {
  const env = await api(page.request, 'POST', '/courses', { title });
  const id: string = env.course.id;
  const l1: string = env.course.lessons[0].id;
  await api(page.request, 'POST', `/courses/${id}/lessons/${l1}/blocks`, { type: 'text', data: text('eins'), requiresCompletion: true });
  await api(page.request, 'PATCH', `/courses/${id}/lessons/${l1}`, { gateAfter: true });
  const l2 = (await api(page.request, 'POST', `/courses/${id}/lessons`, { title: 'Zweite Lektion' })).course.lessons[1].id;
  await api(page.request, 'POST', `/courses/${id}/lessons/${l2}/blocks`, { type: 'text', data: text('zwei') });
  return id;
}

async function openPreview(page: Page, id: string, runtime: 'scorm12' | 'scorm2004') {
  const { url } = await api(page.request, 'POST', `/courses/${id}/preview`, { runtime });
  await page.goto(url);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

const runtimeValues = (page: Page) =>
  page.evaluate(() => (window as unknown as { __scormitRuntime: { values(): Record<string, string> } }).__scormitRuntime.values());

test('Vorschau mit SCORM 2004: Testlaufzeit sieht Fortschritt und Abschluss', async ({ page }) => {
  const id = await sampleCourse(page, 'E2E Player 2004');
  await openPreview(page, id, 'scorm2004');
  await expect(page.getByTestId('runtime')).toContainText('SCORM 2004');
  await expect.poll(async () => (await runtimeValues(page)).Abschluss).toBe('incomplete');
  await expect.poll(async () => (await runtimeValues(page)).Fortschritt).toBe('0.50');

  await page.getByRole('button', { name: 'Weiter' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Zweite Lektion' })).toBeFocused();
  await expect.poll(async () => (await runtimeValues(page)).Abschluss).toBe('completed');
  const v = await runtimeValues(page);
  expect(v.Ort).toBe('1');
  expect(v.Beenden).toBe('normal');
  await expect(page.getByRole('status')).toContainText('abgeschlossen');
});

test('Vorschau mit SCORM 1.2: Status und Weitermachen-Daten', async ({ page }) => {
  const id = await sampleCourse(page, 'E2E Player 1.2');
  await openPreview(page, id, 'scorm12');
  await expect.poll(async () => (await runtimeValues(page)).Status).toBe('incomplete');
  await page.getByRole('button', { name: 'Weiter' }).click();
  await expect.poll(async () => (await runtimeValues(page)).Status).toBe('completed');
  const v = await runtimeValues(page);
  expect(v.suspend_data).toMatch(/^2;1;2;/);
});

test('Vorschau ist abgeschottet: keine Cookies, keine API mit Sitzung', async ({ page }) => {
  const id = await sampleCourse(page, 'E2E Sandbox');
  await openPreview(page, id, 'scorm2004');
  const result = await page.evaluate(async () => {
    let cookie = 'lesbar';
    try { void document.cookie; } catch { cookie = 'gesperrt'; }
    let apiCall = 'erreichbar';
    try {
      const r = await fetch('/api/v1/me', { credentials: 'include' });
      apiCall = `status ${r.status}`;
    } catch { apiCall = 'blockiert'; }
    return { origin: window.origin, cookie, apiCall };
  });
  expect(result.origin).toBe('null');
  expect(result.cookie).toBe('gesperrt');
  expect(result.apiCall).toBe('blockiert');
});

test('Barrierefreiheit (axe, WCAG 2.1 AA) und Tastatur', async ({ page }) => {
  const id = await sampleCourse(page, 'E2E Barrierefreiheit');
  await openPreview(page, id, 'scorm2004');
  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([]);

  // Gesperrte Lektion im Inhaltsverzeichnis, solange der Pflichtblock offen ist? Hier sofort gesehen → frei.
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Zum Inhalt springen' })).toBeFocused();
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'Weiter' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { level: 1, name: 'Zweite Lektion' })).toBeFocused();

  await page.getByRole('button', { name: 'Inhalt' }).press('Enter');
  await expect(page.getByRole('navigation', { name: 'Lektionen' })).toBeVisible();
  const axe2 = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(axe2.violations.map((v) => v.id)).toEqual([]);
});

// --- Offline-HTML über file:// ---------------------------------------------

/** Minimaler ZIP-Leser (zentrales Verzeichnis, stored/deflate) – reicht für unsere Pakete. */
function unzip(buf: Buffer, dest: string) {
  const eocd = buf.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
  const count = buf.readUInt16LE(eocd + 10);
  let p = buf.readUInt32LE(eocd + 16);
  for (let i = 0; i < count; i++) {
    const method = buf.readUInt16LE(p + 10);
    const size = buf.readUInt32LE(p + 20);
    const nameLen = buf.readUInt16LE(p + 28);
    const extraLen = buf.readUInt16LE(p + 30);
    const commentLen = buf.readUInt16LE(p + 32);
    const local = buf.readUInt32LE(p + 42);
    const name = buf.toString('utf8', p + 46, p + 46 + nameLen);
    const start = local + 30 + buf.readUInt16LE(local + 26) + buf.readUInt16LE(local + 28);
    const raw = buf.subarray(start, start + size);
    const data = method === 8 ? inflateRawSync(raw) : raw;
    const target = join(dest, name);
    mkdirSync(dirname(target), { recursive: true });
    writeFileSync(target, data);
    p += 46 + nameLen + extraLen + commentLen;
  }
}

test('Offline-HTML öffnet per file:// ohne Netz', async ({ page, browser }) => {
  const id = await sampleCourse(page, 'E2E Offline');
  await api(page.request, 'PATCH', `/courses/${id}`, { theme: { primaryColor: '#198754', font: 'atkinson-hyperlegible' } });
  const job = await api(page.request, 'POST', `/courses/${id}/exports`, { format: 'html' });
  let status = job;
  for (let i = 0; i < 20 && status.status !== 'done'; i++) {
    await page.waitForTimeout(300);
    status = await api(page.request, 'GET', `/exports/${job.id}`);
  }
  expect(status.status).toBe('done');
  const zip = await (await page.request.get(status.downloadUrl)).body();
  const dir = mkdtempSync(join(tmpdir(), 'scormit-offline-'));
  unzip(zip, dir);

  const ctx = await browser.newContext({ viewport: { width: 375, height: 812 }, offline: true });
  const p = await ctx.newPage();
  const requests: string[] = [];
  const problems: string[] = [];
  p.on('request', (r) => { if (!r.url().startsWith('file:') && !r.url().startsWith('data:')) requests.push(r.url()); });
  p.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()); });
  await p.goto(pathToFileURL(join(dir, 'index.html')).href);
  await expect(p.getByRole('heading', { level: 1 })).toHaveText('Lektion 1');
  await expect(p.getByText('Inhalt eins.')).toBeVisible();
  await p.getByRole('button', { name: 'Weiter' }).click();
  await expect(p.getByRole('heading', { level: 1, name: 'Zweite Lektion' })).toBeVisible();
  const font = await p.evaluate(() => getComputedStyle(document.querySelector('.sc-player')!).fontFamily);
  expect(font).toContain('Atkinson Hyperlegible');
  await expect.poll(() => p.evaluate(() => document.fonts.check('16px "Atkinson Hyperlegible"'))).toBe(true);
  expect(requests).toEqual([]);
  expect(problems).toEqual([]);
  await ctx.close();
});

// --- Stufe 4: Aufgaben ---------------------------------------------------------

test('Aufgaben: Auswahlfrage und Lückentext melden Punkte, Erfolg und Antworten', async ({ page }) => {
  const env = await api(page.request, 'POST', '/courses', { title: 'E2E Aufgaben' });
  const id: string = env.course.id;
  const l1: string = env.course.lessons[0].id;
  await api(page.request, 'PATCH', `/courses/${id}`, {
    settings: { navigation: 'free', completion: 'allLessons', passingScore: 75 },
  });
  await api(page.request, 'POST', `/courses/${id}/lessons/${l1}/blocks`, { type: 'choice', data: {
    mode: 'single', question: 'Was ist ein halber Kuchen?', shuffle: false, points: 1, maxTries: 2, showSolution: true,
    options: [{ id: 'a', text: 'Ein Viertel', correct: false, feedback: 'Das wäre 1/4.' }, { id: 'b', text: 'Die Hälfte', correct: true }],
  } });
  await api(page.request, 'POST', `/courses/${id}/lessons/${l1}/blocks`, { type: 'gapfill', data: {
    mode: 'type', points: 2, scoring: 'perGap', caseSensitive: false, trimSpaces: true, maxTries: 0, showSolution: true,
    instruction: 'Ergänze.', segments: ['Ein halber Kuchen ist ', { gap: 'g1', answers: ['1/2', '0,5'] }, ' Kuchen, die Hauptstadt ist ', { gap: 'g2', answers: ['Berlin'] }, '.'],
  } });
  await openPreview(page, id, 'scorm2004');

  const choice = page.locator('.sc-block-choice');
  await choice.getByLabel('Ein Viertel').check();
  await choice.getByRole('button', { name: 'Antwort prüfen' }).click();
  await expect(choice.getByRole('status')).toContainText('Leider nicht richtig');
  await expect(choice).toContainText('Das wäre 1/4.');
  await choice.getByRole('button', { name: 'Nochmal versuchen' }).click();
  await choice.getByLabel('Die Hälfte').check();
  await choice.getByRole('button', { name: 'Antwort prüfen' }).click();
  await expect(choice.getByRole('status')).toContainText('Richtig!');

  const gap = page.locator('.sc-block-gapfill');
  await gap.getByLabel('Lücke 1').fill(' 0,5 ');
  await gap.getByLabel('Lücke 2').fill('bonn');
  await gap.getByRole('button', { name: 'Antwort prüfen' }).click();
  await expect(gap.getByRole('status')).toContainText('1 von 2 Lücken richtig');
  // 1 + 2 × 0,5 = 2 von 3 Punkten = 67 % < 75 % → nicht bestanden, alles beantwortet
  await expect.poll(async () => (await runtimeValues(page)).Erfolg).toBe('failed');
  expect((await runtimeValues(page)).Punkte).toBe('0.67');

  await gap.getByRole('button', { name: 'Nochmal versuchen' }).click();
  await expect(gap.getByLabel('Lücke 1')).toHaveValue(' 0,5 '); // richtige Lücke bleibt stehen
  await gap.getByLabel('Lücke 2').fill('Berlin');
  await gap.getByRole('button', { name: 'Antwort prüfen' }).click();
  await expect(gap.getByRole('status')).toContainText('Alles richtig');
  await expect.poll(async () => (await runtimeValues(page)).Erfolg).toBe('passed');
  const v = await runtimeValues(page);
  expect(v.Punkte).toBe('1.00');
  expect(v.Abschluss).toBe('completed');
  const count = await page.evaluate(() => (window as unknown as { API_1484_11: { GetValue(k: string): string } }).API_1484_11.GetValue('cmi.interactions._count'));
  expect(Number(count)).toBe(6); // 2 Versuche Auswahlfrage + 2 × 2 Lücken

  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(axe.violations.map((x) => `${x.id}: ${x.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([]);
});
