// Admin → Updates im Handy-Viewport: Ohne Update-Dienst auf dem Server zeigt
// die Seite die laufende Version und den Hinweis, wie Updates dann laufen.
import { expect, test } from '@playwright/test';

test.use({ storageState: 'e2e/.auth/admin.json' });

test('Updates-Seite ohne Update-Dienst', async ({ page }) => {
  await page.goto('/admin/updates');
  await expect(page.getByRole('heading', { name: 'Updates', level: 1 })).toBeVisible();
  const state = page.locator('[data-hs="update-state"]');
  await expect(state).toContainText('Läuft gerade');
  await expect(page.getByText('kein Update-Dienst eingerichtet')).toBeVisible();
  await expect(page.locator('[data-hs="update-release"]')).toHaveCount(0);
  // Nichts ragt über den Rand (375 px).
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);

  const res = await page.request.post('/api/v1/admin/updates', {
    headers: { 'X-CSRF-Token': (await page.context().cookies()).find((c) => c.name === 'csrftoken')?.value ?? '' },
    data: { target: 'v9.9.9', code: '000000' },
  });
  expect(res.status()).toBe(409);
  expect((await res.json()).error.code).toBe('UPDATER_MISSING');
});

test('Lehrkräfte sehen die Updates-Seite nicht', async ({ browser }) => {
  const ctx = await browser.newContext({ storageState: 'e2e/.auth/teacher.json' });
  const res = await ctx.request.get('/api/v1/admin/updates');
  expect(res.status()).toBe(403);
  await ctx.close();
});
