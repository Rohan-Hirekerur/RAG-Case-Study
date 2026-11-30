import { Page, expect, test } from '@playwright/test';

// Phase 3.5 acceptance: Compare tabs collapse their settings and line results up row by row,
// with one view switch for both sides; and every PDF parser gets a word-level page overlay.

const SHOTS = process.env['SHOTS_DIR'];

async function shot(page: Page, name: string): Promise<void> {
  if (!SHOTS) return;
  const size = page.viewportSize();
  await page.setViewportSize({ width: 1440, height: 3200 });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  if (size) await page.setViewportSize(size);
}

async function pick(page: Page, testId: string, option: RegExp): Promise<void> {
  await expect(async () => {
    await page.getByTestId(testId).focus();
    await page.keyboard.press('Enter');
    await page.getByRole('option', { name: option }).click({ timeout: 2_000 });
    await expect(page.getByTestId(testId)).toContainText(option, { timeout: 1_000 });
  }).toPass({ timeout: 30_000 });
}

async function open(page: Page, stage: string, tab: 'Playground' | 'Compare'): Promise<void> {
  expect((await page.request.post('/api/samples/finance/import')).ok()).toBeTruthy();
  await page.goto(`/labs/${stage}`);
  await page.getByRole('tab', { name: tab }).click();
  await pick(page, 'lab-document', /halcyon-annual-report-2025/);
}

test('Compare collapses settings, aligns rows and switches views together', async ({ page }) => {
  test.setTimeout(180_000);
  await open(page, 'chunk', 'Compare');
  await page.getByTestId('run-chunk-compare').click();
  await expect(page.getByTestId('chunk-compare-metrics')).toBeVisible({ timeout: 120_000 });

  await expect(page.getByTestId('toggle-settings')).toContainText('Edit settings');
  await expect(page.getByTestId('summary-a')).toContainText('Fixed-size windows (size 200)');
  await expect(page.getByTestId('chunker-select-A')).toBeHidden();

  // A has more flags than B, yet both overlays start at the same height.
  const overlays = page.getByTestId('chunk-overlay');
  await expect(overlays).toHaveCount(2);
  const [a, b] = [await overlays.nth(0).boundingBox(), await overlays.nth(1).boundingBox()];
  expect(Math.abs((a?.y ?? 0) - (b?.y ?? 1))).toBeLessThan(2);

  await page.getByTestId('view-sizes').first().click();
  await expect(page.getByTestId('token-histogram')).toHaveCount(2);
  await shot(page, 'phase3_5-compare');

  await page.getByTestId('toggle-settings').click();
  await expect(page.getByTestId('chunker-select-A')).toBeVisible();
});
