// Stufe 5 gegen den echten H5P-Dienst: Hub-Installation durch den Superadmin,
// Import nur mit installierten Bibliotheken, Editor-Hülle im iframe, Player mit
// xAPI → SCORM (Vorschau) und ein exportiertes Paket mit drei Inhalten.
import { expect, request, test, type APIRequestContext, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { extname, join } from 'node:path';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname } from 'node:path';
import { inflateRawSync } from 'node:zlib';
import { TEACHER_EMAIL } from './global-setup';

test.describe.configure({ mode: 'serial' });
// Trace-Aufzeichnung blockiert am großen DOM des H5P-Editors (iframe im iframe) den Worker.
test.use({ trace: 'off' });

test.beforeEach(() => { test.skip(hubDown, 'H5P-Hub nicht erreichbar'); });

// Der H5P-Editor setzt window.onbeforeunload; ohne das hier hängt das Schließen des Browsers.
test.afterEach(async ({ context }) => {
  for (const p of context.pages()) await p.close({ runBeforeUnload: false });
});

async function api(ctx: APIRequestContext, method: string, path: string, data?: unknown, multipart?: Record<string, unknown>, timeout?: number) {
  const csrf = (await ctx.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const res = await ctx.fetch(`/api/v1${path}`, { method, data, multipart: multipart as never, headers: { 'X-CSRF-Token': csrf }, timeout });
  const body = res.status() === 204 ? null : await res.json();
  return { status: res.status(), body };
}

async function ok(ctx: APIRequestContext, method: string, path: string, data?: unknown) {
  const r = await api(ctx, method, path, data);
  if (r.status >= 300) throw new Error(`${method} ${path}: ${r.status} ${JSON.stringify(r.body)}`);
  return r.body.data;
}

const TYPES = ['H5P.MultiChoice', 'H5P.TrueFalse', 'H5P.Blanks'];
let lib: Record<string, string> = {};
let hubDown = false;

const PARAMS: Record<string, unknown> = {
  'H5P.MultiChoice': {
    question: '<p>Was ist 2 + 2?</p>',
    answers: [
      { text: '<div>4</div>', correct: true, tipsAndFeedback: { tip: '', chosenFeedback: '', notChosenFeedback: '' } },
      { text: '<div>5</div>', correct: false, tipsAndFeedback: { tip: '', chosenFeedback: '', notChosenFeedback: '' } },
    ],
    behaviour: { enableRetry: true, enableSolutionsButton: true, singlePoint: false, randomAnswers: false, type: 'auto', showSolutionsRequiresInput: true },
  },
  'H5P.TrueFalse': { question: '<p>Die Erde ist rund.</p>', correct: 'true', behaviour: { enableRetry: true, enableSolutionsButton: true } },
  'H5P.Blanks': {
    text: '<p>Ergänze.</p>',
    questions: ['<p>Berlin ist die *Hauptstadt* von Deutschland.</p>'],
    behaviour: { caseSensitive: false, enableRetry: true, enableSolutionsButton: true, autoCheck: false, enableCheckButton: true },
  },
};

async function courseWithH5P(page: Page, title: string, types = TYPES) {
  const env = await ok(page.request, 'POST', '/courses', { title });
  const id: string = env.course.id;
  const lesson: string = env.course.lessons[0].id;
  const blocks: { contentId: string; blockId: string }[] = [];
  for (const t of types) {
    const c = await ok(page.request, 'POST', `/courses/${id}/h5p/contents`, { library: lib[t], title: t, params: PARAMS[t] });
    const b = await ok(page.request, 'POST', `/courses/${id}/lessons/${lesson}/blocks`, {
      type: 'h5p', data: { contentId: c.contentId, library: c.library, title: t, points: 1, completion: 'xapi' },
    });
    blocks.push({ contentId: c.contentId, blockId: b.block.id });
  }
  return { id, lesson, blocks };
}

test.beforeAll(async ({ browser }) => {
  test.setTimeout(300_000);
  const ctx = await browser.newContext({ storageState: 'e2e/.auth/admin.json' });
  const present = await ok(ctx.request, 'GET', '/admin/h5p/libraries');
  if (!present.hubReachable && !present.contentTypes.some((t: { installed: string | null }) => t.installed)) {
    hubDown = true; // z. B. CI ohne Zugang zu api.h5p.org
    await ctx.close();
    return;
  }
  const installed = new Set(present.contentTypes.filter((t: { installed: string | null }) => t.installed).map((t: { machineName: string }) => t.machineName));
  for (const t of TYPES.filter((x) => !installed.has(x))) {
    // Lädt vom H5P-Hub; das dauert je nach Netz deutlich länger als die üblichen 15 s.
    const r = await api(ctx.request, 'POST', `/admin/h5p/libraries/${t}/install`, undefined, undefined, 120_000);
    if (r.status !== 200) throw new Error(`Installieren ${t}: ${r.status} ${JSON.stringify(r.body)}`);
  }
  const types = await ok(ctx.request, 'GET', '/h5p/types');
  lib = Object.fromEntries(types.map((t: { machineName: string; version: string }) => {
    const [maj, min] = t.version.split('.');
    return [t.machineName, `${t.machineName} ${maj}.${min}`];
  }));
  await ctx.close();
});

// --- 5.1 ---------------------------------------------------------------------

/** Minimales ZIP (ohne Kompression) für ein .h5p mit unbekannter Bibliothek. */
function storedZip(files: Record<string, string>): Buffer {
  const crcTable = Array.from({ length: 256 }, (_, n) => {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    return c >>> 0;
  });
  const crc = (b: Buffer) => { let c = 0xffffffff; for (const x of b) c = crcTable[(c ^ x) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const data = Buffer.from(text);
    const nm = Buffer.from(name);
    const head = Buffer.alloc(30);
    head.writeUInt32LE(0x04034b50, 0); head.writeUInt16LE(20, 4); head.writeUInt32LE(crc(data), 14);
    head.writeUInt32LE(data.length, 18); head.writeUInt32LE(data.length, 22); head.writeUInt16LE(nm.length, 26);
    const cen = Buffer.alloc(46);
    cen.writeUInt32LE(0x02014b50, 0); cen.writeUInt16LE(20, 4); cen.writeUInt16LE(20, 6); cen.writeUInt32LE(crc(data), 16);
    cen.writeUInt32LE(data.length, 20); cen.writeUInt32LE(data.length, 24); cen.writeUInt16LE(nm.length, 28); cen.writeUInt32LE(offset, 42);
    locals.push(head, nm, data);
    centrals.push(cen, nm);
    offset += 30 + nm.length + data.length;
  }
  const central = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(Object.keys(files).length, 8); end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(central.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, central, end]);
}

test('5.1 Superadmin installiert aus dem Hub; Upload mit unbekannter Bibliothek → 422', async ({ page, baseURL }) => {
  await page.goto('/admin/h5p');
  for (const t of TYPES) {
    await expect(page.locator('[data-hs="h5p-admin"]')).toContainText(t);
  }
  const { id } = await courseWithH5P(page, 'E2E H5P Import', []);
  await ok(page.request, 'POST', `/courses/${id}/members`, { email: TEACHER_EMAIL, role: 'editor' });
  const teacher = await request.newContext({ baseURL, storageState: 'e2e/.auth/teacher.json' });
  const bad = storedZip({
    'h5p.json': JSON.stringify({ title: 'X', mainLibrary: 'H5P.GibtEsNicht', language: 'de', embedTypes: ['div'],
      preloadedDependencies: [{ machineName: 'H5P.GibtEsNicht', majorVersion: 1, minorVersion: 0 }] }),
    'content/content.json': '{}',
  });
  const r = await api(teacher, 'POST', `/courses/${id}/h5p`, undefined, { file: { name: 'x.h5p', mimeType: 'application/zip', buffer: bad } });
  expect(r.status).toBe(422);
  expect(r.body.error.code).toBe('H5P_LIBRARY_NOT_ALLOWED');
  // Lehrkraft darf nicht installieren
  const inst = await api(teacher, 'POST', '/admin/h5p/libraries/H5P.MultiChoice/install');
  expect(inst.status).toBe(403);
  await teacher.dispose();
});

// --- 5.2 ---------------------------------------------------------------------

test('5.2 H5P-Editor im iframe: bedienbar auf 375 px, Speichern = neue contentId', async ({ page }) => {
  test.setTimeout(120_000);
  const c = await courseWithH5P(page, 'E2E H5P Editor', ['H5P.MultiChoice']);
  const before = c.blocks[0].contentId;
  await page.goto(`/editor/kurs/${c.id}`);
  await page.getByTestId('block-row').getByRole('button').filter({ hasText: 'H5P.MultiChoice' }).tap();
  await page.getByTestId('block-sheet').getByRole('button', { name: 'Inhalt bearbeiten' }).tap();
  const sheet = page.getByTestId('h5p-sheet');
  const frame = page.frameLocator('[data-testid="h5p-frame"]');
  await expect(frame.locator('.h5peditor-form, .h5p-editor-iframe, .h5peditor').first()).toBeVisible({ timeout: 60_000 });
  await expect(sheet.getByRole('button', { name: 'Speichern' })).toBeEnabled({ timeout: 60_000 });
  const overflow = await page.frame({ url: /shell\/editor/ })!.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await sheet.getByRole('button', { name: 'Speichern' }).tap();
  await expect(sheet).toBeHidden({ timeout: 60_000 });
  await expect(page.getByTestId('block-sheet').getByTestId('save-state')).toHaveText(/Gespeichert/);

  const course = await ok(page.request, 'GET', `/courses/${c.id}`);
  const after = course.course.lessons[0].blocks[0].data.contentId;
  expect(after).not.toBe(before);
  const old = await ok(page.request, 'GET', `/courses/${c.id}/h5p/contents/${before}`);
  expect(old.params.question).toBe('<p>Was ist 2 + 2?</p>'); // alte Fassung unverändert
});

// --- 5.3 ---------------------------------------------------------------------

test('5.3 Player: MultiChoice, TrueFalse, Blanks melden über xAPI an SCORM 2004', async ({ page }) => {
  test.setTimeout(120_000);
  const c = await courseWithH5P(page, 'E2E H5P Player');
  const { url } = await ok(page.request, 'POST', `/courses/${c.id}/preview`, { runtime: 'scorm2004' });
  const errors: string[] = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  await page.goto(url);
  const values = () => page.evaluate(() => (window as unknown as { __scormitRuntime: { values(): Record<string, string> } }).__scormitRuntime.values());

  const mc = page.locator('.sc-block-h5p').nth(0);
  await expect(mc.locator('.h5p-question-content, .h5p-answers').first()).toBeVisible({ timeout: 60_000 });
  await mc.locator('.h5p-answer').filter({ hasText: '4' }).first().click();
  await mc.locator('.h5p-question-check-answer').click();

  const tf = page.locator('.sc-block-h5p').nth(1);
  await expect(tf.locator('.h5p-true-false-answer').first()).toBeVisible({ timeout: 30_000 });
  await tf.locator('.h5p-true-false-answer').first().click();
  await tf.locator('.h5p-question-check-answer').click();

  const bl = page.locator('.sc-block-h5p').nth(2);
  await expect(bl.locator('input.h5p-text-input').first()).toBeVisible({ timeout: 30_000 });
  await bl.locator('input.h5p-text-input').first().fill('hauptstadt');
  await bl.locator('.h5p-question-check-answer').click();

  await expect.poll(async () => (await values()).Abschluss, { timeout: 20_000 }).toBe('completed');
  const v = await values();
  expect(Number(v.Punkte)).toBeGreaterThan(0.6); // MultiChoice und Blanks richtig, TrueFalse je nach Reihenfolge
  const count = await page.evaluate(() => (window as unknown as { API_1484_11: { GetValue(k: string): string } }).API_1484_11.GetValue('cmi.interactions._count'));
  expect(Number(count)).toBeGreaterThanOrEqual(3);
  expect(errors.filter((e) => /Content Security Policy|Refused/.test(e))).toEqual([]);
});

// --- 5.4 ---------------------------------------------------------------------

function unzip(buf: Buffer, dest: string): string[] {
  const names: string[] = [];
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
    const target = join(dest, name);
    mkdirSync(dirname(target), { recursive: true });
    writeFileSync(target, method === 8 ? inflateRawSync(raw) : raw);
    names.push(name);
    p += 46 + nameLen + extraLen + commentLen;
  }
  return names;
}

const MIME: Record<string, string> = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.png': 'image/png', '.svg': 'image/svg+xml', '.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf', '.gif': 'image/gif' };

test('5.4 Export mit drei H5P-Inhalten: Bibliotheken einmal, Paket spielt ohne Dienst', async ({ page, browser }) => {
  test.setTimeout(180_000);
  const c = await courseWithH5P(page, 'E2E H5P Export');
  const job = await ok(page.request, 'POST', `/courses/${c.id}/exports`, { format: 'scorm2004' });
  let status = job;
  for (let i = 0; i < 60 && status.status !== 'done' && status.status !== 'failed'; i++) {
    await page.waitForTimeout(500);
    status = await ok(page.request, 'GET', `/exports/${job.id}`);
  }
  expect(status.status, status.error).toBe('done');
  const dir = mkdtempSync(join(tmpdir(), 'scormit-h5p-'));
  const names = unzip(await (await page.request.get(status.downloadUrl)).body(), dir);
  const libDirs = new Set(names.filter((n) => n.startsWith('h5p/libraries/')).map((n) => n.split('/')[2]));
  const questionDirs = [...libDirs].filter((d) => d.startsWith('H5P.Question-'));
  expect(questionDirs.length).toBe(1); // gemeinsame Abhängigkeit nur einmal
  expect([...libDirs].some((d) => d.startsWith('H5PEditor.'))).toBe(false);
  for (const b of c.blocks) expect(names).toContain(`h5p/content/${b.contentId}/h5p.json`);

  // Paket aus dem Dateisystem abspielen, mit der Testlaufzeit des Players statt HTML-Share.
  // Testlaufzeit aus dem lokalen Player-Build (npm run build in editor/)
  const runtime = readFileSync(join(process.cwd(), '..', 'app', 'player_dist', 'runtime.js'));
  const ctx = await browser.newContext({ viewport: { width: 375, height: 812 } });
  await ctx.route('http://paket.test/**', async (route) => {
    const path = decodeURIComponent(new URL(route.request().url()).pathname).replace(/^\//, '') || 'index.html';
    if (path === 'runtime.js') return route.fulfill({ body: runtime, contentType: 'text/javascript' });
    try {
      let body = readFileSync(join(dir, path));
      if (path === 'index.html') body = Buffer.from(body.toString().replace('<script src="player.js">', '<script src="runtime.js" data-runtime="scorm2004"></script><script src="player.js">'));
      return route.fulfill({ body, contentType: MIME[extname(path)] ?? 'application/octet-stream' });
    } catch {
      return route.fulfill({ status: 404, body: '' });
    }
  });
  const p = await ctx.newPage();
  await p.goto('http://paket.test/index.html');
  await expect(p.locator('.sc-block-h5p').nth(0).locator('.h5p-answer').first()).toBeVisible({ timeout: 60_000 });
  await p.locator('.sc-block-h5p').nth(0).locator('.h5p-answer').filter({ hasText: '4' }).first().click();
  await p.locator('.sc-block-h5p').nth(0).locator('.h5p-question-check-answer').click();
  await expect.poll(() => p.evaluate(() => (window as unknown as { API_1484_11: { GetValue(k: string): string } }).API_1484_11.GetValue('cmi.interactions._count'))).toBe('1');
  await ctx.close();
});
