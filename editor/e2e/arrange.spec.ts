// Stufe 9b: Akkordeon, Zuordnen und Reihenfolge – im Editor anlegen (375 px),
// in der Vorschau nur mit Tippen/Tastatur lösen, SCORM-Interaktionen und axe prüfen.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

async function api(ctx: APIRequestContext, method: string, path: string, data?: unknown) {
  const csrf = (await ctx.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const res = await ctx.fetch(`/api/v1${path}`, { method, data, headers: { 'X-CSRF-Token': csrf } });
  if (!res.ok()) throw new Error(`${method} ${path}: ${res.status()} ${await res.text()}`);
  return (await res.json()).data;
}

const getValue = (page: Page, key: string) =>
  page.evaluate((k) => (window as unknown as { API_1484_11: { GetValue(k: string): string } }).API_1484_11.GetValue(k), key);

test('Akkordeon, Zuordnen, Reihenfolge anlegen und lösen (375 px)', async ({ page }) => {
  const env = await api(page.request, 'POST', '/courses', { title: 'E2E Zuordnen und Sortieren' });
  const id: string = env.course.id;
  await page.goto(`/editor/kurs/${id}`);

  // Zuordnen im Editor: Vorlage anpassen, Paar und falschen Eintrag ergänzen
  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Zuordnen' }).tap();
  let sheet = page.getByTestId('block-sheet');
  await sheet.getByRole('button', { name: 'Paar hinzufügen' }).tap();
  await sheet.getByLabel('Paar 3 links').fill('Kuh');
  await sheet.getByLabel('Paar 3 rechts').fill('muht');
  await sheet.getByRole('button', { name: 'Falschen Eintrag hinzufügen' }).tap();
  await sheet.getByLabel('Falscher Eintrag 1').fill('quakt');
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();

  // Reihenfolge: Einträge in richtiger Reihenfolge, einen nach oben schieben
  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Reihenfolge' }).tap();
  sheet = page.getByTestId('block-sheet');
  await sheet.getByLabel('Eintrag 1', { exact: true }).fill('Ei');
  await sheet.getByLabel('Eintrag 2', { exact: true }).fill('Raupe');
  await sheet.getByLabel('Eintrag 3', { exact: true }).fill('Schmetterling');
  await sheet.getByRole('button', { name: 'Eintrag hinzufügen' }).tap();
  await sheet.getByLabel('Eintrag 4', { exact: true }).fill('Puppe');
  await sheet.getByRole('button', { name: 'Eintrag 4 nach oben' }).tap();
  await expect(sheet.getByLabel('Eintrag 3', { exact: true })).toHaveValue('Puppe');
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();

  // Akkordeon
  await page.getByRole('button', { name: 'Block hinzufügen' }).tap();
  await page.getByTestId('add-sheet').getByRole('button', { name: 'Akkordeon' }).tap();
  sheet = page.getByTestId('block-sheet');
  await sheet.getByLabel('Überschrift 1').fill('Was ist eine Raupe?');
  await expect(sheet.getByTestId('save-state')).toHaveText(/Gespeichert/);
  await sheet.getByRole('button', { name: 'Fertig' }).tap();

  const course = (await api(page.request, 'GET', `/courses/${id}`)).course;
  const [match, sort, accordion] = course.lessons[0].blocks;
  expect(match.data.pairs.map((p: { right: string }) => p.right)).toEqual(['bellt', 'miaut', 'muht']);
  expect(match.data.distractors).toEqual([{ id: 'x1', text: 'quakt' }]);
  expect(sort.data.items.map((i: { text: string }) => i.text)).toEqual(['Ei', 'Raupe', 'Puppe', 'Schmetterling']);
  expect(accordion.data.items[0].title).toBe('Was ist eine Raupe?');

  // Vorschau mit SCORM 2004
  const { url } = await api(page.request, 'POST', `/courses/${id}/preview`, { runtime: 'scorm2004' });
  await page.goto(url);

  const m = page.locator('.sc-block-match');
  await m.getByLabel('Gehört zu „Hund“').selectOption({ label: 'bellt' });
  await m.getByLabel('Gehört zu „Katze“').selectOption({ label: 'miaut' });
  await m.getByLabel('Gehört zu „Kuh“').selectOption({ label: 'quakt' });
  await m.getByRole('button', { name: 'Zuordnung prüfen' }).tap();
  await expect(m.getByRole('status')).toContainText('Noch nicht ganz richtig');
  await m.getByRole('button', { name: 'Nochmal versuchen' }).tap();
  await m.getByLabel('Gehört zu „Kuh“').selectOption({ label: 'muht' });
  await m.getByRole('button', { name: 'Zuordnung prüfen' }).tap();
  await expect(m.getByRole('status')).toContainText('Alles richtig zugeordnet');

  // Reihenfolge nur mit Pfeil-Knöpfen (Tastatur), bis sie stimmt
  const s = page.locator('.sc-block-sort');
  const target = ['Ei', 'Raupe', 'Puppe', 'Schmetterling'];
  for (let pos = 0; pos < target.length; pos++) {
    for (;;) {
      const texts = await s.locator('.sc-sort-text').allTextContents();
      const at = texts.indexOf(target[pos]);
      if (at === pos) break;
      const up = s.getByRole('button', { name: `„${target[pos]}“ nach oben` });
      await up.focus();
      await page.keyboard.press('Enter');
    }
  }
  await expect(s.locator('[aria-live="polite"]').first()).toContainText('ist jetzt an Stelle');
  await s.getByRole('button', { name: 'Reihenfolge prüfen' }).tap();
  await expect(s.locator('.sc-feedback-area')).toContainText('Richtige Reihenfolge');

  // Akkordeon: beide Abschnitte öffnen → Kurs erledigt
  const a = page.locator('.sc-block-accordion');
  for (const summary of await a.locator('summary').all()) await summary.tap();
  await expect.poll(() => getValue(page, 'cmi.completion_status')).toBe('completed');

  expect(await getValue(page, 'cmi.interactions._count')).toBe('3');
  expect(await getValue(page, 'cmi.interactions.0.type')).toBe('matching');
  expect(await getValue(page, 'cmi.interactions.0.result')).toBe('incorrect');
  expect(await getValue(page, 'cmi.interactions.1.learner_response')).toBe('p1[.]p1[,]p2[.]p2[,]p3[.]p3');
  expect(await getValue(page, 'cmi.interactions.2.type')).toBe('sequencing');
  expect(await getValue(page, 'cmi.interactions.2.result')).toBe('correct');

  const scroll = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(scroll).toBeLessThanOrEqual(0);
  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(axe.violations.map((x) => `${x.id}: ${x.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([]);
});
