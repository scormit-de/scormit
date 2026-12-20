// Bildschirmfotos für die Hilfe (docs/hilfe/bilder) aus einem Wegwerf-Stapel.
//
// Aufruf über dev/doku-screenshots.sh (baut den Stapel und setzt DOKU_TARGET).
// Richtet die frische Instanz mit erfundenen Konten (@demo.example.org) und
// Kursen ein und nimmt danach jedes Bild aus SHOTS auf – Desktop 1440×900,
// die Handy-Bilder (*-mobil-*) mit 390×844. Erneut ausführbar: Auf einem schon
// eingerichteten Stapel (DOKU_KEEP=1) werden nur die Bilder neu aufgenommen.
//
//   node ../scripts/doku-screenshots/aufnahmen.mjs               alle Bilder
//   node ../scripts/doku-screenshots/aufnahmen.mjs export benutzer   nur Bilder, deren Name so beginnt
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { acceptTerms, api, BASE, DESKTOP, file, launch, login, MOBILE, newPage, OUT, snap } from './lib.mjs';

const TARGET = process.env.DOKU_TARGET;
if (!TARGET) throw new Error('DOKU_TARGET fehlt (IP:Port des Demo-Stapels) – Aufruf über dev/doku-screenshots.sh');
const STATE = path.resolve(process.cwd(), '..', 'dev', '.doku-state.json');
const DOMAIN = 'demo.example.org';
const pw = () => randomBytes(15).toString('base64url');

const PEOPLE = {
  ada: { first: 'Ada', last: 'Albrecht', role: 'superadmin' },
  jonas: { first: 'Jonas', last: 'Peters', role: 'admin' },
  lena: { first: 'Lena', last: 'Berger', role: 'teacher' },
  tom: { first: 'Tom', last: 'Wiese', role: 'teacher' },
  mira: { first: 'Mira', last: 'Schulte', role: 'teacher' },
};
const email = (key) => `${PEOPLE[key].first}.${PEOPLE[key].last}@${DOMAIN}`.toLowerCase();

// --- Inhalte ---------------------------------------------------------------------

const p = (text) => ({ type: 'paragraph', content: [{ type: 'text', text }] });
const h = (level, text) => ({ type: 'heading', attrs: { level }, content: [{ type: 'text', text }] });
const doc = (...content) => ({ doc: { type: 'doc', content } });

/** Erfundenes Bild (Tortendiagramm „drei Viertel“) per Canvas im Browser. */
async function pieChart(page) {
  return page.evaluate(() => {
    const c = document.createElement('canvas');
    c.width = 640; c.height = 400;
    const g = c.getContext('2d');
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, 640, 400);
    const cx = 220, cy = 200, r = 150;
    for (let i = 0; i < 4; i++) {
      g.beginPath(); g.moveTo(cx, cy);
      g.arc(cx, cy, r, -Math.PI / 2 + i * Math.PI / 2, -Math.PI / 2 + (i + 1) * Math.PI / 2);
      g.closePath();
      g.fillStyle = i < 3 ? '#198754' : '#e9ecef'; g.fill();
      g.strokeStyle = '#212529'; g.lineWidth = 3; g.stroke();
    }
    g.fillStyle = '#212529'; g.font = 'bold 64px sans-serif'; g.fillText('3/4', 430, 225);
    return c.toDataURL('image/png').split(',')[1];
  });
}

async function upload(page, name, type, buffer, extra = {}) {
  return api(page, 'POST', '/api/v1/media', null, { files: [file('file', name, type, buffer)], form: extra });
}

async function addBlock(page, courseId, lessonId, type, data, more = {}) {
  const r = await api(page, 'POST', `/api/v1/courses/${courseId}/lessons/${lessonId}/blocks`, { type, data, ...more });
  return r.block.id;
}

async function addLesson(page, courseId, title, gateAfter = false) {
  const c = await api(page, 'POST', `/api/v1/courses/${courseId}/lessons`, { title, gateAfter });
  return c.course.lessons[c.course.lessons.length - 1].id;
}

async function newCourse(page, title) {
  const r = await api(page, 'POST', '/api/v1/courses', { title });
  return { id: r.course.id, l1: r.course.lessons[0].id };
}

async function invite(admin, key) {
  const person = PEOPLE[key];
  const r = await api(admin, 'POST', '/api/v1/admin/users', {
    first_name: person.first, last_name: person.last, email: email(key),
    role: person.role === 'admin' ? 'admin' : 'teacher', mode: 'invite',
  });
  return { token: r.invite_link.split('/').pop(), id: r.user.id };
}

async function redeem(browser, token, password) {
  const page = await newPage(browser);
  await api(page, 'POST', `/auth/invite/${token}`, null, { form: { password }, ok: [200, 303, 0] });
  await acceptTerms(page);
  await page.context().close();
}

function psql(sql) {
  const cmd = process.env.DOKU_COMPOSE;
  if (!cmd) return console.warn('DOKU_COMPOSE fehlt – HTML-Share-Zustände werden nicht gesetzt');
  // Git-Bash-Pfade (/c/…) versteht docker.exe nicht: in C:/… umschreiben.
  const parts = cmd.split(' ').map((a) => a.replace(/^\/([a-z])\//i, (_, d) => `${d.toUpperCase()}:/`));
  execFileSync(parts[0], [...parts.slice(1), 'exec', '-T', 'db', 'psql', '-U', 'scormit', '-d', 'scormit', '-c', sql], { stdio: 'inherit' });
}

async function setup(browser) {
  const accounts = Object.fromEntries(Object.keys(PEOPLE).map((k) => [k, { email: email(k), password: pw() }]));
  const ada = await newPage(browser);
  await api(ada, 'POST', '/api/v1/setup/welcome');
  await api(ada, 'POST', '/api/v1/setup/admin', {
    first_name: PEOPLE.ada.first, last_name: PEOPLE.ada.last, email: accounts.ada.email, password: accounts.ada.password,
  });
  await api(ada, 'POST', '/api/v1/setup/branding', { share_host: new URL(BASE).host, app_name: 'Scormit', theme_color: '#0d6efd' });
  await api(ada, 'POST', '/api/v1/setup/mail/skip');
  await api(ada, 'POST', '/api/v1/setup/finish');
  await acceptTerms(ada);

  // Funktionen einschalten, die die Hilfe zeigt; Anbindungen mit erfundenen Adressen.
  await api(ada, 'PATCH', '/api/v1/admin/settings', {
    signup_codes_enabled: true, mcp_enabled: true, audit_retention_days: 180,
    mail_host: `mail.${DOMAIN}`, mail_port: 587, mail_security: 'starttls', mail_auth: true,
    mail_user: `scormit@${DOMAIN}`, mail_password: pw(), mail_from: `scormit@${DOMAIN}`,
    iserv_issuer: `https://iserv.${DOMAIN}`, iserv_client_id: 'scormit-demo', iserv_client_secret: pw(),
    htmlshare_url: `https://share.${DOMAIN}`, htmlshare_partner_key: `sk_partner_${randomBytes(12).toString('hex')}`,
  });
  for (const t of ['H5P.TrueFalse', 'H5P.MultiChoice', 'H5P.DragText']) {
    await api(ada, 'POST', `/api/v1/admin/h5p/libraries/${t}/install`)
      .catch((e) => console.warn(`H5P ${t}: ${e.message}`));
  }

  for (const key of ['jonas', 'lena', 'tom', 'mira']) {
    const { token } = await invite(ada, key);
    await redeem(browser, token, accounts[key].password);
  }
  // Eine offene Einladung für die Liste
  await api(ada, 'POST', '/api/v1/admin/users', {
    first_name: 'Paul', last_name: 'Neumann', email: `paul.neumann@${DOMAIN}`, role: 'teacher', mode: 'invite',
  });
  const day = 24 * 3600 * 1000;
  await api(ada, 'POST', '/api/v1/admin/signup-invites', {
    kind: 'pool', label: 'Fortbildung Lernmodule 12.11.', count: 30, expires_at: new Date(Date.now() + 14 * day).toISOString(),
  });
  await api(ada, 'POST', '/api/v1/admin/signup-invites', {
    kind: 'batch', label: 'Referendariat Mathe 2026', count: 12, expires_at: new Date(Date.now() + 90 * day).toISOString(),
  });
  // Wartungs-Banner für später (noch nicht aktiv)
  await api(ada, 'PUT', '/api/v1/admin/maintenance/banner', {
    text: 'Am Dienstag ab 18 Uhr ist Scormit für etwa 10 Minuten nicht erreichbar (Update).',
    start_at: new Date(Date.now() + 3 * day).toISOString(), end_at: new Date(Date.now() + 4 * day).toISOString(),
  }).catch((e) => console.warn(`Banner: ${e.message}`));

  // Kurse der Lehrkraft Lena Berger
  const lena = await newPage(browser);
  await login(lena, accounts.lena.email, accounts.lena.password);
  const ids = {};

  const a = await newCourse(lena, 'Bruchrechnen, Klasse 6');
  ids.main = a.id;
  await api(lena, 'PATCH', `/api/v1/courses/${a.id}/lessons/${a.l1}`, { title: 'Was ist ein Bruch?', gateAfter: true });
  ids.text = await addBlock(lena, a.id, a.l1, 'text', doc(
    h(2, 'Teile vom Ganzen'),
    p('Ein Bruch beschreibt einen Teil von einem Ganzen. Oben steht der Zähler, unten der Nenner: $\\frac{3}{4}$ heißt „drei von vier gleich großen Teilen“.'),
    p('Schau dir das Bild an und überlege, welcher Teil gefärbt ist.'),
  ), { requiresCompletion: true });
  const img = await upload(lena, 'torte.png', 'image/png', Buffer.from(await pieChart(lena), 'base64'));
  ids.image = await addBlock(lena, a.id, a.l1, 'image', {
    media: img.ref, decorative: false, alt: 'Kreis in vier gleiche Teile geteilt, drei Teile sind grün gefärbt',
    caption: 'Drei Viertel sind gefärbt.', credit: 'Grafik: Scormit-Demo, CC0', width: 'medium',
  });
  const vtt = 'WEBVTT\n\n00:00.000 --> 00:02.500\nWir teilen eine Pizza in vier Stücke.\n';
  const clip = readFileSync(path.join(process.cwd(), 'e2e', 'clip.mp4'));
  const vid = await upload(lena, 'pizza.mp4', 'video/mp4', clip, { convert: 'false' });
  const track = await upload(lena, 'pizza.vtt', 'text/vtt', Buffer.from(vtt));
  ids.media = await addBlock(lena, a.id, a.l1, 'media', {
    kind: 'video', media: vid.ref, title: 'Erklärvideo: Eine Pizza in Viertel teilen',
    tracks: [{ media: track.ref, lang: 'de', label: 'Deutsch', kind: 'subtitles' }],
    transcript: 'Wir teilen eine Pizza in vier gleich große Stücke. Jedes Stück ist ein Viertel.',
  }, { requiresCompletion: true });
  ids.math = await addBlock(lena, a.id, a.l1, 'math', {
    latex: '\\frac{1}{2} + \\frac{1}{4} = \\frac{3}{4}', alt: 'ein halb plus ein Viertel gleich drei Viertel',
  });

  const l2 = await addLesson(lena, a.id, 'Üben');
  ids.choice = await addBlock(lena, a.id, l2, 'choice', {
    mode: 'single', question: 'Welcher Bruch ist größer als $\\frac{1}{2}$?', shuffle: true, points: 1, maxTries: 2, showSolution: true,
    options: [
      { id: 'a', text: '$\\frac{1}{3}$', correct: false, feedback: 'Ein Drittel ist kleiner als die Hälfte.' },
      { id: 'b', text: '$\\frac{3}{4}$', correct: true },
      { id: 'c', text: '$\\frac{2}{5}$', correct: false },
      { id: 'd', text: '$\\frac{1}{4}$', correct: false },
    ],
    feedback: { correct: 'Richtig!', incorrect: 'Leider nicht richtig.' },
  });
  ids.gapfill = await addBlock(lena, a.id, l2, 'gapfill', {
    mode: 'type', points: 2, scoring: 'perGap', caseSensitive: false, trimSpaces: true, maxTries: 0, showSolution: true,
    instruction: 'Ergänze die Lücken.',
    segments: ['Bei $\\frac{3}{4}$ ist 3 der ', { gap: 'g1', answers: ['Zähler'] }, ' und 4 der ',
      { gap: 'g2', answers: ['Nenner'], hint: 'steht unten' }, '. Ein halber Kuchen ist ', { gap: 'g3', answers: ['1/2', '0,5'] }, ' Kuchen.'],
  });
  ids.match = await addBlock(lena, a.id, l2, 'match', {
    instruction: 'Ordne jedem Bruch die Dezimalzahl zu.', points: 1, scoring: 'perItem', maxTries: 0, showSolution: true,
    pairs: [
      { id: 'p1', left: { text: '1/2' }, right: '0,5' },
      { id: 'p2', left: { text: '1/4' }, right: '0,25' },
      { id: 'p3', left: { text: '3/4' }, right: '0,75' },
    ],
    distractors: [{ id: 'x1', text: '0,4' }],
  });
  await addBlock(lena, a.id, l2, 'sort', {
    instruction: 'Sortiere von klein nach groß.', points: 1, scoring: 'perItem', maxTries: 0, showSolution: true,
    items: [{ id: 's1', text: '1/8' }, { id: 's2', text: '1/4' }, { id: 's3', text: '1/2' }, { id: 's4', text: '3/4' }],
  });
  await addBlock(lena, a.id, l2, 'accordion', {
    items: [{ title: 'Tipp: gleiche Nenner', body: 'Mach die Nenner gleich, dann vergleichst du nur die Zähler.' },
      { title: 'Tipp: Dezimalzahl', body: 'Teile den Zähler durch den Nenner.' }], allowMultiple: true,
  });
  await api(lena, 'PATCH', `/api/v1/courses/${a.id}`, {
    description: 'Einstieg in die Bruchrechnung mit Bild, Video und Übungen.',
    settings: { navigation: 'sequential', completion: 'allLessons', passingScore: 60 },
    theme: { primaryColor: '#198754', font: 'atkinson-hyperlegible' },
  });
  await api(lena, 'POST', `/api/v1/courses/${a.id}/versions`, { note: 'Erste Fassung' });
  await api(lena, 'POST', `/api/v1/courses/${a.id}/versions`, { note: 'vor dem Umbau der Übungen' });
  for (const key of ['tom', 'mira']) {
    await api(lena, 'POST', `/api/v1/courses/${a.id}/members`, { email: email(key), role: key === 'tom' ? 'editor' : 'viewer' });
  }

  // Zweiter Kurs mit Hinweisen für „Kurs prüfen“
  const b = await newCourse(lena, 'Wasserkreislauf, Klasse 5');
  ids.check = b.id;
  await addBlock(lena, b.id, b.l1, 'text', doc(h(2, 'Wohin fließt das Wasser?'), p('Wasser verdunstet, bildet Wolken und fällt als Regen.')));
  await addBlock(lena, b.id, b.l1, 'image', { media: img.ref, decorative: false, alt: 'IMG_2041.jpg' });
  await addBlock(lena, b.id, b.l1, 'media', { kind: 'video', media: vid.ref, title: 'Versuch: Wasser verdunstet' });
  await addLesson(lena, b.id, 'Lektion 2');

  // Dritter Kurs von Tom, Lena arbeitet mit
  const tom = await newPage(browser);
  await login(tom, accounts.tom.email, accounts.tom.password);
  const c = await newCourse(tom, 'Satzglieder erkennen');
  await addBlock(tom, c.id, c.l1, 'text', doc(p('Subjekt, Prädikat, Objekt – wer tut was?')));
  await api(tom, 'POST', `/api/v1/courses/${c.id}/members`, { email: email('lena'), role: 'editor' });

  // Konto-Sicherung und API-Token für Lena
  await api(lena, 'PUT', '/api/v1/me/backups/settings', { mode: 'remind', intervalDays: 14 }).catch((e) => console.warn(`Sicherung: ${e.message}`));
  await api(lena, 'POST', '/api/v1/me/backups');
  await api(lena, 'POST', '/api/v1/api-tokens', {
    name: 'Claude Code Laptop', scopes: ['courses:read', 'courses:write', 'media:write'], expires_in_days: 90,
  });

  // HTML-Share-Zustände ohne echte HTML-Share-Instanz (der Stapel ist eine Attrappe)
  psql(`update users set htmlshare_link_ref = 'demo-' || id, htmlshare_link_status = case lower(email)
        when '${email('lena')}' then 'confirmed' when '${email('tom')}' then 'pending' when '${email('mira')}' then 'rejected' end
        where lower(email) in ('${email('lena')}', '${email('tom')}', '${email('mira')}')`);

  for (const pg of [ada, lena, tom]) await pg.context().close();
  const state = { accounts, ids };
  writeFileSync(STATE, JSON.stringify(state, null, 2));
  return state;
}

// --- Aufnahmen ---------------------------------------------------------------------

async function openEditor(page, id) {
  await page.goto(`${BASE}/editor/kurs/${id}`);
  await page.getByTestId('course-title').waitFor();
  await page.waitForTimeout(500);
}
async function courseMenu(page, entry) {
  await page.getByRole('button', { name: 'Kursmenü' }).click();
  await page.locator('dialog[aria-label="Kurs"]').getByRole('button', { name: entry }).click();
}
async function openBlock(page, blockId) {
  await page.locator(`#b-${blockId} .sc-block-main`).click();
  await page.getByTestId('block-sheet').waitFor();
  await page.waitForTimeout(400);
}
async function addSheet(page) {
  await page.getByRole('button', { name: 'Block hinzufügen' }).first().click();
  await page.getByTestId('add-sheet').waitFor();
}
async function scrollToHeading(page, text) {
  const el = page.getByRole('heading', { name: text }).first();
  await el.scrollIntoViewIfNeeded();
  await page.evaluate(() => window.scrollBy(0, -80));
}

const L = 'lehrkraefte';
const A = 'admin';
const SHOTS = {
  // Lehrkräfte
  'schnellstart-1': ['lena', async (pg) => {
    await pg.goto(`${BASE}/dashboard`); await pg.getByTestId('course-row').first().waitFor();
    await snap(pg, L, 'schnellstart-1', { highlight: '[data-hs="editor-root"] button.btn-primary' });
  }],
  'schnellstart-2': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await addSheet(pg); await snap(pg, L, 'schnellstart-2'); }],
  'schnellstart-mobil-1': ['lena', async (pg) => {
    await pg.goto(`${BASE}/dashboard`); await pg.getByTestId('course-row').first().waitFor(); await snap(pg, L, 'schnellstart-mobil-1');
  }, MOBILE],
  'schnellstart-mobil-2': ['lena', async (pg) => {
    await pg.goto(`${BASE}/dashboard`); await pg.getByTestId('course-row').first().waitFor();
    await pg.locator('.navbar-toggler').click(); await pg.waitForTimeout(400);
    await pg.locator('[data-hs="nav-hilfe"] > a').click();
    await snap(pg, L, 'schnellstart-mobil-2', { highlight: '[data-hs="nav-hilfe"] .dropdown-menu' });
  }, MOBILE],
  'kurse-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main);
    await pg.getByRole('button', { name: 'Kursmenü' }).click();
    await pg.getByTestId('course-delete').waitFor();
    await snap(pg, L, 'kurse-1', { highlight: '[data-testid="course-duplicate"]' });
  }],
  'lektionen-und-bloecke-1': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await snap(pg, L, 'lektionen-und-bloecke-1'); }],
  'lektionen-und-bloecke-2': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main);
    await pg.locator(`#b-${s.ids.image}`).getByRole('button', { name: 'Block: Aktionen' }).click();
    await pg.getByTestId('actions-sheet').waitFor(); await snap(pg, L, 'lektionen-und-bloecke-2');
  }],
  'lektionen-und-bloecke-mobil-1': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await snap(pg, L, 'lektionen-und-bloecke-mobil-1'); }, MOBILE],
  'lektionen-und-bloecke-mobil-2': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main);
    await pg.locator(`#b-${s.ids.image}`).getByRole('button', { name: 'Block: Aktionen' }).click();
    await pg.getByTestId('actions-sheet').waitFor(); await snap(pg, L, 'lektionen-und-bloecke-mobil-2');
  }, MOBILE],
  'texte-bilder-formeln-1': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await openBlock(pg, s.ids.text); await snap(pg, L, 'texte-bilder-formeln-1'); }],
  'texte-bilder-formeln-2': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main); await addSheet(pg);
    await pg.getByTestId('add-sheet').getByRole('button', { name: 'Bild', exact: true }).click();
    const sheet = pg.getByTestId('new-image-sheet'); await sheet.waitFor();
    await sheet.getByTestId('image-file').setInputFiles({ name: 'torte.png', mimeType: 'image/png', buffer: Buffer.from(await pieChart(pg), 'base64') });
    // Ohne Alternativtext: zeigt das rot markierte Pflichtfeld.
    await pg.waitForTimeout(800); await snap(pg, L, 'texte-bilder-formeln-2');
  }],
  'texte-bilder-formeln-3': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await openBlock(pg, s.ids.math); await snap(pg, L, 'texte-bilder-formeln-3'); }],
  'fragen-und-uebungen-1': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await openBlock(pg, s.ids.choice); await snap(pg, L, 'fragen-und-uebungen-1'); }],
  'fragen-und-uebungen-mobil-1': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await openBlock(pg, s.ids.choice); await snap(pg, L, 'fragen-und-uebungen-mobil-1'); }, MOBILE],
  'fragen-und-uebungen-2': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await openBlock(pg, s.ids.gapfill); await snap(pg, L, 'fragen-und-uebungen-2'); }],
  'fragen-und-uebungen-3': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await openBlock(pg, s.ids.match); await snap(pg, L, 'fragen-und-uebungen-3'); }],
  'video-und-audio-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main); await addSheet(pg);
    await pg.getByTestId('add-sheet').getByRole('button', { name: 'Video oder Audio' }).click();
    const sheet = pg.getByTestId('new-media-sheet'); await sheet.waitFor();
    await sheet.getByTestId('media-file').setInputFiles({ name: 'versuch.mp4', mimeType: 'video/mp4', buffer: readFileSync(path.join(process.cwd(), 'e2e', 'clip.mp4')) });
    await sheet.getByTestId('media-choice').waitFor(); await pg.waitForTimeout(500);
    await snap(pg, L, 'video-und-audio-1');
  }],
  'video-und-audio-2': ['lena', async (pg, s) => { await openEditor(pg, s.ids.main); await openBlock(pg, s.ids.media); await snap(pg, L, 'video-und-audio-2'); }],
  'h5p-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main); await addSheet(pg);
    await pg.getByTestId('add-sheet').getByRole('button', { name: 'H5P-Inhalt anlegen' }).click();
    await pg.getByTestId('h5p-sheet').waitFor();
    await pg.frameLocator('[data-testid="h5p-frame"]').locator('body').waitFor();
    await pg.waitForTimeout(6000); await snap(pg, L, 'h5p-1');
  }],
  'pruefen-und-vorschau-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.check);
    await pg.getByRole('button', { name: 'Kurs prüfen', exact: true }).click();
    await pg.getByTestId('problem').first().waitFor(); await snap(pg, L, 'pruefen-und-vorschau-1');
  }],
  'pruefen-und-vorschau-2': ['lena', async (pg, s) => {
    const r = await api(pg, 'POST', `/api/v1/courses/${s.ids.main}/preview`, { runtime: 'scorm2004' });
    await pg.goto(BASE + r.url); await pg.waitForTimeout(2500);
    await snap(pg, L, 'pruefen-und-vorschau-2');
  }],
  'kurseinstellungen-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main); await courseMenu(pg, /Kurseinstellungen/);
    await pg.getByTestId('course-settings').waitFor(); await snap(pg, L, 'kurseinstellungen-1');
  }],
  'versionen-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main); await courseMenu(pg, 'Versionen');
    await pg.getByTestId('version-row').first().waitFor(); await snap(pg, L, 'versionen-1');
  }],
  'mitarbeit-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main); await courseMenu(pg, /Mitarbeit/);
    await pg.locator('dialog[aria-label="Mitarbeit"]').getByText(/Wiese/).first().waitFor(); await snap(pg, L, 'mitarbeit-1');
  }],
  'export-1': ['lena', async (pg, s) => {
    await openEditor(pg, s.ids.main); await courseMenu(pg, 'Exportieren');
    const sheet = pg.getByTestId('export-sheet'); await sheet.waitFor();
    await sheet.getByRole('button', { name: 'Export starten' }).click();
    await sheet.getByTestId('export-download').waitFor({ timeout: 60000 }); await pg.waitForTimeout(1500);
    await snap(pg, L, 'export-1');
  }],
  'profil-1': ['lena', async (pg) => { await pg.goto(`${BASE}/profil`); await pg.waitForTimeout(1500); await snap(pg, L, 'profil-1'); }],
  'sicherung-1': ['lena', async (pg) => {
    await pg.goto(`${BASE}/profil#sicherung`);
    const card = pg.locator('[data-hs="my-backups"]'); await card.getByRole('link', { name: 'Herunterladen' }).waitFor({ timeout: 60000 });
    await card.scrollIntoViewIfNeeded(); await pg.evaluate(() => window.scrollBy(0, -70));
    await snap(pg, L, 'sicherung-1');
  }],
  'api-tokens-und-ki-1': ['lena', async (pg) => { await pg.goto(`${BASE}/einstellungen`); await pg.waitForTimeout(1500); await snap(pg, L, 'api-tokens-und-ki-1'); }],

  // Administration
  'konfiguration-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/settings`); await pg.waitForTimeout(1500); await snap(pg, A, 'konfiguration-1'); }],
  'konfiguration-2': ['ada', async (pg) => {
    await pg.goto(`${BASE}/admin/settings`); await pg.waitForTimeout(1500); await scrollToHeading(pg, /Anmeldung über IServ/); await snap(pg, A, 'konfiguration-2');
  }],
  'konfiguration-3': ['ada', async (pg) => {
    await pg.goto(`${BASE}/admin/settings`); await pg.waitForTimeout(1500); await scrollToHeading(pg, /^Funktionen$/); await snap(pg, A, 'konfiguration-3');
  }],
  'rollen-und-rechte-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/permissions`); await pg.waitForTimeout(1500); await snap(pg, A, 'rollen-und-rechte-1'); }],
  'benutzer-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/users`); await pg.getByText(/Berger/).first().waitFor(); await snap(pg, A, 'benutzer-1'); }],
  'benutzer-2': ['ada', async (pg) => {
    await pg.goto(`${BASE}/admin/users`); await pg.getByText(/Berger/).first().waitFor();
    await pg.getByRole('button', { name: /Einladen/ }).first().click();
    const modal = pg.locator('.modal').filter({ hasText: 'Lehrkraft einladen' }); await modal.locator('input').first().waitFor();
    const inputs = modal.locator('input');
    await inputs.nth(0).fill('Emil'); await inputs.nth(1).fill('Hartmann'); await inputs.nth(2).fill(`emil.hartmann@${DOMAIN}`);
    await snap(pg, A, 'benutzer-2');
  }],
  'benutzer-mobil-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/users`); await pg.getByText(/Berger/).first().waitFor(); await snap(pg, A, 'benutzer-mobil-1'); }, MOBILE],
  'einladungscodes-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/einladungen`); await pg.getByText('Referendariat Mathe 2026').waitFor(); await snap(pg, A, 'einladungscodes-1'); }],
  'html-share-konten-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/htmlshare`); await pg.getByText(/Berger/).first().waitFor(); await snap(pg, A, 'html-share-konten-1'); }],
  'h5p-inhaltstypen-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/h5p`); await pg.waitForTimeout(3000); await snap(pg, A, 'h5p-inhaltstypen-1'); }],
  'audit-log-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/audit`); await pg.getByText('login.success').first().waitFor(); await snap(pg, A, 'audit-log-1'); }],
  'nutzungsbedingungen-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/nutzungsbedingungen`); await pg.waitForTimeout(1500); await snap(pg, A, 'nutzungsbedingungen-1'); }],
  'wartung-1': ['ada', async (pg) => { await pg.goto(`${BASE}/admin/wartung`); await pg.waitForTimeout(1500); await snap(pg, A, 'wartung-1'); }],
};

// --- Ablauf ------------------------------------------------------------------------

const browser = await launch(TARGET);
const state = existsSync(STATE) && process.env.DOKU_KEEP ? JSON.parse(readFileSync(STATE, 'utf8')) : await setup(browser);
const sessions = {};
async function session(key) {
  if (!sessions[key]) {
    const page = await newPage(browser);
    await login(page, state.accounts[key].email, state.accounts[key].password);
    sessions[key] = await page.context().storageState();
    await page.context().close();
  }
  return sessions[key];
}

const only = process.argv.slice(2);
let failed = 0;
for (const [name, [who, run, viewport]] of Object.entries(SHOTS)) {
  if (only.length && !only.some((o) => name.startsWith(o))) continue;
  const page = await newPage(browser, viewport ?? DESKTOP, await session(who));
  try {
    await run(page, state);
    console.log(`ok   ${name}`);
  } catch (e) {
    failed++;
    console.log(`FEHLER ${name}: ${e.message.split('\n')[0]}`);
    await page.screenshot({ path: path.join(OUT, `..`, `..`, `..`, 'dev', `doku-fehler-${name}.png`) }).catch(() => {});
  }
  await page.context().close();
}
await browser.close();
process.exit(failed ? 1 : 0);
