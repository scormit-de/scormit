// Stufe 2b im Handy-Viewport (375 px): bedienbar, Sortieren per Finger, Konflikt bei 409,
// Bild mit Alt-Text-Pflicht, Prüfen springt zum Block.
import { expect, request, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { deflateSync } from 'node:zlib';
import { TEACHER_EMAIL } from './global-setup';

const text = (t: string) => ({ doc: { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: t }] }] } });

async function api(ctx: APIRequestContext, method: string, path: string, data?: unknown, headers: Record<string, string> = {}) {
  const state = await ctx.storageState();
  const csrf = state.cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const res = await ctx.fetch(`/api/v1${path}`, { method, data, headers: { 'X-CSRF-Token': csrf, ...headers } });
  if (!res.ok()) throw new Error(`${method} ${path}: ${res.status()} ${await res.text()}`);
  return res.status() === 204 ? null : (await res.json()).data;
}

async function newCourse(page: Page, title: string, blocks: string[] = []) {
  const env = await api(page.request, 'POST', '/courses', { title });
  const id: string = env.course.id;
  const lesson: string = env.course.lessons[0].id;
  const created = [];
  for (const b of blocks) created.push((await api(page.request, 'POST', `/courses/${id}/lessons/${lesson}/blocks`, { type: 'text', data: text(b) })).block);
  return { id, lesson, blocks: created };
}

/** Kleines PNG ohne Bibliothek (4×4, eine Farbe). */
function png(): Buffer {
  const crcTable = Array.from({ length: 256 }, (_, n) => {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    return c >>> 0;
  });
  const crc = (buf: Buffer) => {
    let c = 0xffffffff;
    for (const b of buf) c = crcTable[(c ^ b) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };
  const chunk = (type: string, data: Buffer) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const c = Buffer.alloc(4); c.writeUInt32BE(crc(td));
    return Buffer.concat([len, td, c]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(4, 0); ihdr.writeUInt32BE(4, 4); ihdr[8] = 8; ihdr[9] = 2;
  const raw = Buffer.concat(Array.from({ length: 4 }, () => Buffer.from([0, ...Array(4).fill([30, 120, 200]).flat()])));
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', ihdr),
    chunk('IDAT', deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}

/** Ziehen per Finger über echte Touch-Ereignisse (Chromium/Edge, CDP). */
async function touchDrag(page: Page, from: Locator, to: Locator) {
  const a = (await from.boundingBox())!;
  const b = (await to.boundingBox())!;
  const cdp = await page.context().newCDPSession(page);
  const sx = a.x + a.width / 2, sy = a.y + a.height / 2;
  const ex = b.x + b.width / 2, ey = b.y + b.height / 2;
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: sx, y: sy }] });
  await page.waitForTimeout(350); // länger als die Haltezeit des TouchSensors (150 ms)
  for (let i = 1; i <= 12; i++) {
    await cdp.send('Input.dispatchTouchEvent', {
      type: 'touchMove', touchPoints: [{ x: sx + ((ex - sx) * i) / 12, y: sy + ((ey - sy) * i) / 12 }],
    });
    await page.waitForTimeout(25);
  }
  await page.waitForTimeout(100);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await cdp.detach();
}

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

test('Kurs anlegen, Text schreiben, Autosave – auf 375 px', async ({ page }) => {
  await page.goto('/dashboard');
  await expect(page.getByRole('heading', { name: 'Meine Kurse' })).toBeVisible();
  await noHorizontalScroll(page);

  await page.getByRole('button', { name: 'Neuer Kurs' }).tap();
  await page.getByLabel('Titel').fill('E2E Bruchrechnen');
  await page.getByRole('button', { name: 'Anlegen' }).tap();
  await expect(page).toHaveURL(/\/editor\/kurs\/[0-9a-f-]{36}$/);
  await expect(page.getByTestId('course-title')).toHaveText('E2E Bruchrechnen');
  await noHorizontalScroll(page);

  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Text', exact: true }).tap();
  const sheet = page.getByTestId('block-sheet');
  const prose = sheet.locator('.ProseMirror');
  await prose.tap();
  await page.keyboard.type('Ein Bruch hat Zähler und Nenner.');
  await sheet.getByRole('button', { name: 'Fett' }).tap();
  await page.keyboard.type(' Wichtig!');
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await noHorizontalScroll(page);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();

  await expect(page.getByTestId('block-row')).toContainText('Ein Bruch hat Zähler und Nenner. Wichtig!');
  await page.reload();
  await expect(page.getByTestId('block-row')).toContainText('Wichtig!');
});

test('Blöcke per Finger sortieren', async ({ page }) => {
  const c = await newCourse(page, 'E2E Sortieren', ['Erster', 'Zweiter', 'Dritter']);
  await page.goto(`/editor/kurs/${c.id}`);
  const rows = page.getByTestId('block-row');
  await expect(rows).toHaveCount(3);

  await touchDrag(page, page.getByTestId(`handle-${c.blocks[2].id}`), page.getByTestId(`handle-${c.blocks[0].id}`));
  await expect(rows.nth(0)).toContainText('Dritter');
  await expect(rows.nth(1)).toContainText('Erster');
  await expect(rows.nth(2)).toContainText('Zweiter');

  await page.reload();
  await expect(rows.nth(0)).toContainText('Dritter');
  const course = await api(page.request, 'GET', `/courses/${c.id}`);
  expect(course.course.lessons[0].blocks.map((b: { id: string }) => b.id))
    .toEqual([c.blocks[2].id, c.blocks[0].id, c.blocks[1].id]);
});

test('Konflikt-Hinweis bei 409', async ({ page, baseURL }) => {
  const c = await newCourse(page, 'E2E Konflikt', ['Original']);
  const me = await api(page.request, 'GET', '/me');
  expect(me.role).toBe('superadmin');
  await api(page.request, 'POST', `/courses/${c.id}/members`, { email: TEACHER_EMAIL, role: 'editor' });

  await page.goto(`/editor/kurs/${c.id}`);
  await page.getByTestId('block-row').getByRole('button').filter({ hasText: 'Original' }).tap();
  const sheet = page.getByTestId('block-sheet');
  await expect(sheet.locator('.ProseMirror')).toContainText('Original');

  // Die Lehrkraft ändert denselben Block, während er hier offen ist.
  const other = await request.newContext({ baseURL, storageState: 'e2e/.auth/teacher.json' });
  await api(other, 'PATCH', `/courses/${c.id}/blocks/${c.blocks[0].id}`, { data: text('Fassung der Kollegin') },
    { 'If-Match': '"1"' });
  await other.dispose();

  await sheet.locator('.ProseMirror').tap();
  await page.keyboard.press('End');
  await page.keyboard.type(' meine Ergänzung');
  const conflict = sheet.getByTestId('conflict');
  await expect(conflict).toBeVisible();
  await expect(conflict).toContainText('Fassung der Kollegin');
  await noHorizontalScroll(page);

  await conflict.getByRole('button', { name: 'Andere übernehmen' }).tap();
  await expect(conflict).toBeHidden();
  await expect(sheet.locator('.ProseMirror')).toHaveText('Fassung der Kollegin');
  await sheet.getByRole('button', { name: 'Fertig' }).tap();
  await expect(page.getByTestId('block-row')).toContainText('Fassung der Kollegin');
});

test('Bild hinzufügen: Alternativtext ist Pflicht', async ({ page }) => {
  const c = await newCourse(page, 'E2E Bild');
  await page.goto(`/editor/kurs/${c.id}`);
  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Bild' }).tap();
  const sheet = page.getByTestId('new-image-sheet');
  await sheet.getByTestId('image-file').setInputFiles({ name: 'tafel.png', mimeType: 'image/png', buffer: png() });
  await expect(sheet.locator('.sc-image-preview img')).toBeVisible();
  const insert = sheet.getByRole('button', { name: 'Bild einfügen' });
  await expect(insert).toBeDisabled();
  await expect(sheet.getByText('Bitte beschreibe das Bild')).toBeVisible();

  await sheet.getByRole('textbox', { name: /^Alternativtext/ }).fill('Blaues Quadrat auf weißem Grund');
  await expect(insert).toBeEnabled();
  await noHorizontalScroll(page);
  await insert.tap();
  await expect(page.getByTestId('block-row')).toContainText('Blaues Quadrat auf weißem Grund');
});

test('Prüfen springt zum Block', async ({ page }) => {
  const c = await newCourse(page, 'E2E Prüfen', ['Einleitung', 'Mehr Text', 'Noch mehr', 'Und weiter']);
  const media = await page.request.post('/api/v1/media', {
    headers: { 'X-CSRF-Token': (await page.request.storageState()).cookies.find((k) => k.name === 'csrftoken')!.value },
    multipart: { file: { name: 'x.png', mimeType: 'image/png', buffer: png() } },
  });
  const ref = (await media.json()).data.ref;
  const img = await api(page.request, 'POST', `/courses/${c.id}/lessons/${c.lesson}/blocks`,
    { type: 'image', data: { media: ref, decorative: false, alt: 'IMG_1234.jpg' } });

  await page.goto(`/editor/kurs/${c.id}`);
  await page.getByRole('button', { name: 'Kurs prüfen', exact: true }).tap();
  const problem = page.getByTestId('check-sheet').getByTestId('problem').filter({ hasText: 'Dateiname' });
  await problem.tap();
  const row = page.locator(`#b-${img.block.id}`);
  await expect(row).toHaveClass(/sc-highlight/);
  await expect(row).toBeInViewport();
});

test('Ansehen-Rolle kann nichts ändern', async ({ page, browser }) => {
  const c = await newCourse(page, 'E2E Nur lesen', ['Lesestoff']);
  await api(page.request, 'POST', `/courses/${c.id}/members`, { email: TEACHER_EMAIL, role: 'viewer' });
  const ctx = await browser.newContext({
    storageState: 'e2e/.auth/teacher.json', viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true,
  });
  const p = await ctx.newPage();
  await p.goto(`/editor/kurs/${c.id}`);
  await expect(p.getByText('Du kannst diesen Kurs nur ansehen.')).toBeVisible();
  await expect(p.getByRole('button', { name: 'Block hinzufügen' })).toHaveCount(0);
  await expect(p.getByTestId(`handle-${c.blocks[0].id}`)).toHaveCount(0);
  await ctx.close();
});

test('Auswahlfrage und Lückentext im Editor anlegen (375 px)', async ({ page }) => {
  const c = await newCourse(page, 'E2E Aufgaben anlegen');
  await page.goto(`/editor/kurs/${c.id}`);

  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Auswahlfrage' }).tap();
  let sheet = page.getByTestId('block-sheet');
  await sheet.getByLabel('Frage', { exact: true }).fill('Welche Zahl ist gerade?');
  await sheet.getByLabel('Antwort 1', { exact: true }).fill('4');
  await sheet.getByLabel('Antwort 2', { exact: true }).fill('7');
  await sheet.getByRole('button', { name: 'Antwort hinzufügen' }).tap();
  await sheet.getByLabel('Antwort 3', { exact: true }).fill('9');
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await noHorizontalScroll(page);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();
  await expect(page.getByTestId('block-row').first()).toContainText('Welche Zahl ist gerade?');

  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Lückentext' }).tap();
  sheet = page.getByTestId('block-sheet');
  const field = sheet.getByLabel('Text mit Lücken');
  await field.fill('Ein halber Kuchen ist [1/2 | 0,5] Kuchen');
  await expect(sheet.getByTestId('gap-item')).toHaveCount(1);
  await field.fill('Ein halber Kuchen ist [1/2 | 0,5 Kuchen');
  await expect(sheet.getByText('nicht geschlossen')).toBeVisible();
  await field.fill('Ein halber Kuchen ist [1/2 | 0,5] Kuchen, ein Viertel ist [1/4].');
  await expect(sheet.getByTestId('gap-item')).toHaveCount(2);
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();

  const course = await api(page.request, 'GET', `/courses/${c.id}`);
  const [choice, gapfill] = course.course.lessons[0].blocks;
  expect(choice.data.options.map((o: { text: string }) => o.text)).toEqual(['4', '7', '9']);
  expect(gapfill.data.segments).toEqual(['Ein halber Kuchen ist ', { gap: 'g1', answers: ['1/2', '0,5'] }, ' Kuchen, ein Viertel ist ', { gap: 'g2', answers: ['1/4'] }, '.']);
});

test('Kurseinstellungen: Bestehensgrenze, Schrift und Farbe im Editor (375 px)', async ({ page }) => {
  const c = await newCourse(page, 'E2E Einstellungen', ['Text']);
  const errors: string[] = [];
  page.on('console', (m) => { if (m.type() === 'error' && /Content Security Policy/.test(m.text())) errors.push(m.text()); });
  await page.goto(`/editor/kurs/${c.id}`);
  await page.getByRole('button', { name: 'Kursmenü' }).tap();
  await page.getByRole('button', { name: /Kurseinstellungen/ }).tap();
  const sheet = page.getByTestId('course-settings');
  await sheet.getByLabel('Nacheinander: die nächste erst nach der vorherigen').check();
  await sheet.getByLabel('Bestehensgrenze in Prozent').fill('60');
  await sheet.getByLabel('Schrift').selectOption('andika');
  await noHorizontalScroll(page);
  await sheet.getByRole('button', { name: 'Speichern' }).tap();
  await expect(sheet).toBeHidden();
  const course = await api(page.request, 'GET', `/courses/${c.id}`);
  expect(course.course.settings).toEqual({ navigation: 'sequential', completion: 'allLessons', passingScore: 60 });
  expect(course.course.theme.font).toBe('andika');
  // Admin-Seiten mit Alpine laufen trotz CSP
  await page.goto('/admin/settings');
  await expect(page.locator('#hsUrl')).toBeVisible();
  expect(errors).toEqual([]);
});
