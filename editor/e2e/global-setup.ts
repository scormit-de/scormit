// Frischer Stapel: Einrichtung per API, Superadmin und eine Lehrkraft anlegen,
// Sitzungen als storageState ablegen. Zugangsdaten entstehen hier zufällig und
// verlassen diesen Lauf nicht (nur Wegwerf-Stapel von dev/e2e.sh).
import { request, type APIRequestContext, type FullConfig } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';

export const ADMIN_EMAIL = 'e2e-admin@example.com';
export const TEACHER_EMAIL = 'e2e-lehrkraft@example.com';

async function csrf(ctx: APIRequestContext): Promise<string> {
  await ctx.get('/healthz');
  const state = await ctx.storageState();
  return state.cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
}

async function ok(res: Awaited<ReturnType<APIRequestContext['post']>>, what: string) {
  if (!res.ok() && res.status() !== 303) throw new Error(`${what}: ${res.status()} ${await res.text()}`);
  return res;
}

async function acceptTerms(ctx: APIRequestContext, token: string) {
  const terms = await (await ctx.get('/api/v1/me/terms')).json();
  await ok(await ctx.post('/api/v1/me/accept-terms', {
    headers: { 'X-CSRF-Token': token }, data: { version: terms.data.version },
  }), 'Nutzungsbedingungen');
}

export default async function globalSetup(config: FullConfig) {
  const baseURL = config.projects[0].use.baseURL!;
  const host = new URL(baseURL).hostname;
  // Derselbe Stapel ein zweites Mal (z. B. -g für einen Test): Sitzungen wiederverwenden.
  if (existsSync('e2e/.auth/ready')) return;
  mkdirSync('e2e/.auth', { recursive: true });

  const admin = await request.newContext({ baseURL });
  let token = await csrf(admin);
  const h = () => ({ 'X-CSRF-Token': token });
  await ok(await admin.post('/api/v1/setup/welcome', { headers: h() }), 'welcome');
  await ok(await admin.post('/api/v1/setup/admin', {
    headers: h(),
    data: { first_name: 'E2E', last_name: 'Admin', email: ADMIN_EMAIL, password: randomBytes(18).toString('base64url') },
  }), 'admin');
  token = await csrf(admin);
  await ok(await admin.post('/api/v1/setup/branding', {
    headers: h(), data: { share_host: host, app_name: 'Scormit E2E', theme_color: '#0d6efd', confirm_host_mismatch: true },
  }), 'branding');
  await ok(await admin.post('/api/v1/setup/mail/skip', { headers: h() }), 'mail');
  await ok(await admin.post('/api/v1/setup/finish', { headers: h() }), 'finish');
  await acceptTerms(admin, token);

  const invite = await ok(await admin.post('/api/v1/admin/users', {
    headers: h(),
    data: { first_name: 'Lea', last_name: 'Lehrkraft', email: TEACHER_EMAIL, role: 'teacher', mode: 'invite' },
  }), 'invite');
  const link: string = (await invite.json()).data.invite_link;
  await admin.storageState({ path: 'e2e/.auth/admin.json' });

  const teacher = await request.newContext({ baseURL });
  const tt = await csrf(teacher);
  await ok(await teacher.post(`/auth/invite/${link.split('/').pop()}`, {
    headers: { 'X-CSRF-Token': tt },
    form: { password: randomBytes(18).toString('base64url') },
    maxRedirects: 0,
  }), 'Einladung einlösen');
  await acceptTerms(teacher, await csrf(teacher));
  await teacher.storageState({ path: 'e2e/.auth/teacher.json' });
  writeFileSync('e2e/.auth/ready', new Date().toISOString());

  await admin.dispose();
  await teacher.dispose();
}
