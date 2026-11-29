import { Page, expect, test } from '@playwright/test';

// Phase 3 acceptance: the Chunking lab. Fixed-size windows cut the finance table mid-row and
// the lab flags it; structure-aware chunking keeps it whole and evidence containment rises.
// Semantic chunking shows its distance curve, enrichers change only what is embedded, and a
// mismatched tokenizer reveals silent truncation.

const SHOTS = process.env['SHOTS_DIR'];

async function shot(page: Page, name: string): Promise<void> {
  if (!SHOTS) return;
  // The app scrolls inside its own container, so make the viewport tall enough to see results.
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

async function openTab(page: Page, tab: 'Playground' | 'Compare'): Promise<void> {
  const response = await page.request.post('/api/samples/finance/import');
  expect(response.ok()).toBeTruthy();
  await page.goto('/labs/chunk');
  await page.getByRole('tab', { name: tab }).click();
  await pick(page, 'lab-document', /halcyon-annual-report-2025/);
}

async function chunk(page: Page): Promise<void> {
  await page.getByTestId('run-chunk').click();
  await expect(page.getByTestId('chunk-count')).toBeVisible({ timeout: 120_000 });
  await expect(page.getByTestId('run-chunk')).toBeEnabled({ timeout: 120_000 });
}

test('fixed windows cut the table; structure-aware keeps it whole', async ({ page }) => {
  test.setTimeout(180_000);
  await openTab(page, 'Playground');
  await pick(page, 'chunker-select', /Fixed-size/);
  await chunk(page);
  await expect(page.getByTestId('chunk-flags')).toContainText('cut mid-row');
  await expect(page.getByTestId('tables-cut')).toContainText('1/1');
  await expect(page.getByTestId('chunk-overlay')).toContainText('Cloud Services');
  await shot(page, 'phase3-fixed');

  await pick(page, 'chunker-select', /Structure-aware/);
  await chunk(page);
  await expect(page.getByTestId('tables-cut')).toContainText('0/1');
  await expect(page.getByTestId('containment')).toContainText('7/8');
  await expect(page.getByTestId('chunk-flags-clear')).toBeVisible();

  await page.getByTestId('view-evidence').click();
  await expect(page.getByTestId('evidence-table')).toContainText('lost');
  await expect(page.getByText(/all 2 quotes in chunk/)).toBeVisible();
  await shot(page, 'phase3-structure');
});

test('Compare: containment rises from fixed windows to structure-aware', async ({ page }) => {
  test.setTimeout(180_000);
  await openTab(page, 'Compare');
  await page.getByTestId('run-chunk-compare').click();
  const table = page.getByTestId('chunk-compare-metrics');
  await expect(table).toBeVisible({ timeout: 120_000 });
  const containment = table.getByRole('row', { name: /Evidence containment/ });
  await expect(containment).toContainText('5/8');
  await expect(containment).toContainText('7/8');
  await expect(table.getByRole('row', { name: /Tables cut/ })).toContainText('1 of 1');
  await expect(page.getByTestId('chunk-compare-quotes')).toContainText('split');
  await shot(page, 'phase3-compare');
});

test('semantic curve, breadcrumb in embed_text, and silent truncation', async ({ page }) => {
  test.setTimeout(240_000);
  await openTab(page, 'Playground');

  await pick(page, 'chunker-select', /Semantic/);
  await chunk(page);
  await page.getByTestId('view-curve').click();
  await expect(page.getByTestId('distance-curve')).toBeVisible();
  await expect(page.getByText(/threshold 0\.\d+/)).toBeVisible();
  await shot(page, 'phase3-semantic');

  await pick(page, 'chunker-select', /Structure-aware/);
  await page.getByTestId('toggle-enricher.breadcrumb').click();
  await pick(page, 'tokenizer-select', /MiniLM/);
  await chunk(page);
  await expect(page.getByTestId('truncated')).toContainText(/^\s*1/);
  await expect(page.getByTestId('chunk-flags')).toContainText('256-token limit');
  await page.getByTestId('view-sizes').click();
  await expect(page.getByTestId('token-histogram')).toBeVisible();

  await page.getByRole('radio', { name: 'Text' }).click();
  await page.locator('.seg', { hasText: 'Cloud Services | 412.6' }).first().click();
  const embedded = page.getByTestId('inspector-embed');
  await expect(embedded).toContainText('Halcyon Ridge Industries plc > Segment performance');
  await shot(page, 'phase3-inspector');
});
