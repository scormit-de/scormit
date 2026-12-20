// Hilfsfunktionen für aufnahmen.mjs: Browser, Anmeldung, API-Aufrufe, Bilder.
// Alles läuft im Browser gegen scormit.demo.example.org (Umleitung per
// --host-resolver-rules), damit Cookies, CSRF und Adressen wie im Betrieb sind.
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
import path from 'node:path';

// Playwright aus editor/node_modules (das Skript läuft mit cwd editor/).
const require = createRequire(path.join(process.cwd(), 'package.json'));
const { chromium } = require('@playwright/test');

export const HOST = 'scormit.demo.example.org';
export const BASE = `http://${HOST}`;
export const DESKTOP = { width: 1440, height: 900 };
export const MOBILE = { width: 390, height: 844 };
export const OUT = path.resolve(process.cwd(), '..', 'docs', 'hilfe', 'bilder');

export async function launch(target) {
  return chromium.launch({
    channel: process.env.SCORMIT_E2E_CHANNEL ?? 'chrome',
    args: [`--host-resolver-rules=MAP ${HOST} ${target}`],
  });
}

export async function newPage(browser, viewport = DESKTOP, storageState) {
  const mobile = viewport.width < 768;
  const ctx = await browser.newContext({
    viewport,
    deviceScaleFactor: mobile ? 2 : 1,
    isMobile: mobile,
    hasTouch: mobile,
    locale: 'de-DE',
    timezoneId: 'Europe/Berlin',
    colorScheme: 'light',
    storageState,
  });
  const page = await ctx.newPage();
  await page.goto(BASE + '/healthz');
  return page;
}

const API_JS = async ({ method, url, json, form, files }) => {
  const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const opt = { method, credentials: 'same-origin', redirect: 'manual', headers: { 'X-CSRF-Token': decodeURIComponent(csrf) } };
  if (json !== null) {
    opt.headers['Content-Type'] = 'application/json';
    opt.body = JSON.stringify(json);
  } else if (files || form) {
    const fd = files ? new FormData() : new URLSearchParams();
    for (const [k, v] of Object.entries(form || {})) fd.append(k, v);
    for (const f of files || []) {
      const bin = atob(f.b64);
      const u = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
      fd.append(f.field, new Blob([u], { type: f.type }), f.name);
    }
    opt.body = fd;
  }
  const r = await fetch(url, opt);
  const t = await r.text();
  let d = null;
  try { d = JSON.parse(t); } catch (e) { /* kein JSON */ }
  return { status: r.status, data: d, text: t.slice(0, 600) };
};

export async function api(page, method, url, json, { form, files, ok = [200, 201, 202, 204] } = {}) {
  const res = await page.evaluate(API_JS, { method, url, json: json ?? null, form: form ?? null, files: files ?? null });
  if (!ok.includes(res.status)) throw new Error(`${method} ${url} → ${res.status}: ${res.text}`);
  const d = res.data;
  return d && typeof d === 'object' && 'data' in d ? d.data : d;
}

export function file(field, name, type, buffer) {
  return { field, name, type, b64: Buffer.from(buffer).toString('base64') };
}

export async function acceptTerms(page) {
  const terms = await api(page, 'GET', '/api/v1/me/terms');
  if (terms && terms.needs_acceptance) {
    await api(page, 'POST', '/api/v1/me/accept-terms', { version: terms.version });
  }
}

export async function login(page, email, password) {
  await api(page, 'POST', '/api/v1/auth/login', { email, password });
  await acceptTerms(page);
}

const HIGHLIGHT_JS = (sel) => {
  const el = [...document.querySelectorAll(sel)].find((e) => e.getClientRects().length);
  if (!el) return false;
  el.style.outline = '3px solid #dc3545';
  el.style.outlineOffset = '3px';
  if (!el.style.borderRadius) el.style.borderRadius = '6px';
  return true;
};

/** Bild unter docs/hilfe/bilder/<bereich>/<name>.png ablegen (optional rot umrahmt). */
export async function snap(page, area, name, { highlight, fullPage = false } = {}) {
  await page.waitForLoadState('networkidle').catch(() => {});
  // Blinkende Schreibmarke und Übergänge stören beim Vergleich der Bilder.
  await page.addStyleTag({ content: '*{caret-color:transparent!important;transition:none!important;animation:none!important}' });
  if (highlight) {
    const found = await page.evaluate(HIGHLIGHT_JS, highlight);
    if (!found) throw new Error(`Hervorheben: ${highlight} nicht gefunden`);
  }
  await page.waitForTimeout(400);
  const dir = path.join(OUT, area);
  mkdirSync(dir, { recursive: true });
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage });
}
