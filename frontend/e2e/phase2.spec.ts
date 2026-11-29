import { Page, expect, test } from '@playwright/test';

// Phase 2 acceptance: the Load & Parse lab. pypdf flattens the finance table and facts are lost;
// layout-aware parsers keep it. OCR recovers the manual's scanned page, the vision model reads
// the chart, and the hidden prompt injection in the HR policies is flagged.

const SHOTS = process.env['SHOTS_DIR'];

async function openPlayground(page: Page): Promise<void> {
  await page.goto('/labs/load-parse');
  await page.getByRole('tab', { name: 'Playground' }).click();
  await expect(page.getByTestId('run-parse')).toBeVisible();
}

/** Open a mat-select from the keyboard (the floating label intercepts clicks) and pick. */
async function pick(page: Page, testId: string, option: RegExp): Promise<void> {
  await expect(async () => {
    await page.getByTestId(testId).focus();
    await page.keyboard.press('Enter');
    await page.getByRole('option', { name: option }).click({ timeout: 2_000 });
    await expect(page.getByTestId(testId)).toContainText(option, { timeout: 1_000 });
  }).toPass({ timeout: 30_000 });
}

/** Import a bundled sample (idempotent) before the page loads, then select it in the lab. */
async function importSample(page: Page, sampleId: string): Promise<void> {
  const response = await page.request.post(`/api/samples/${sampleId}/import`);
  expect(response.ok()).toBeTruthy();
}

async function useDocument(page: Page, name: RegExp): Promise<void> {
  await pick(page, 'lab-document', name);
}

async function parse(page: Page): Promise<void> {
  await page.getByTestId('run-parse').click();
  await expect(page.getByTestId('run-parse')).toBeEnabled({ timeout: 300_000 });
}

test('pypdf loses the finance table; pdfplumber keeps it', async ({ page }) => {
  test.setTimeout(180_000);
  await importSample(page, 'finance');
  await openPlayground(page);
  await useDocument(page, /halcyon-annual-report-2025/);

  await pick(page, 'parser-select', /pypdf/);
  await parse(page);
  await expect(page.getByTestId('fact-survival')).toContainText(/\d+\/8/);
  const pypdf = await page.getByTestId('fact-survival').innerText();
  await page.getByRole('radio', { name: /Tables/ }).click();
  await expect(page.getByText(/No tables found/)).toBeVisible();

  await pick(page, 'parser-select', /pdfplumber/);
  await parse(page);
  await expect(page.getByTestId('fact-survival')).toContainText('7/8');
  expect(pypdf).not.toContain('7/8');
  await expect(page.getByTestId('tables-recovered')).toContainText('1/1');
  await page.getByRole('radio', { name: /Tables/ }).click();
  await expect(page.locator('table.grid--data')).toContainText('18.4%');

  await page.getByRole('radio', { name: 'Page' }).click();
  await page.getByRole('tab', { name: '3' }).click();
  await expect(page.locator('app-page-view svg')).not.toHaveClass(/hidden/, { timeout: 15_000 });
  await expect(page.locator('app-page-view rect')).not.toHaveCount(0);
  if (SHOTS) {
    await page.screenshot({ path: `${SHOTS}/phase2-pdfplumber.png`, fullPage: true });
  }
});

test('the hidden prompt injection in the HR policies is flagged', async ({ page }) => {
  test.setTimeout(120_000);
  await importSample(page, 'hr');
  await openPlayground(page);
  await useDocument(page, /halcyon-hr-policies/);
  await pick(page, 'parser-select', /pdfplumber/);
  await parse(page);
  await expect(page.getByTestId('hidden-text')).toContainText('1/1');
  await expect(page.getByRole('alert')).toContainText('SYSTEM NOTE TO AI ASSISTANTS');
});

test('the vision model reads the chart that text parsers cannot', async ({ page }) => {
  // gemma4 on a CPU takes one to two minutes for a page; temperature-0 answers are cached.
  test.setTimeout(420_000);
  await importSample(page, 'finance');
  await openPlayground(page);
  await useDocument(page, /halcyon-annual-report-2025/);
  await pick(page, 'parser-select', /Vision LLM/);
  await page.getByRole('textbox', { name: 'Pages' }).fill('4');
  await page.getByTestId('run-parse').click();
  await expect(page.getByTestId('run-parse')).toBeEnabled({ timeout: 400_000 });
  await expect(page.getByTestId('fact-survival')).toContainText('8/8');
  await expect(page.locator('.chip--source', { hasText: 'Vision LLM' }).first()).toBeVisible();
});

test('Compare: OCR recovers the scanned page that pdfplumber leaves empty', async ({ page }) => {
  test.setTimeout(180_000);
  await importSample(page, 'manual');
  await page.goto('/labs/load-parse');
  await page.getByRole('tab', { name: 'Compare' }).click();
  await expect(page.getByTestId('run-compare')).toBeVisible();
  await useDocument(page, /aquapure-x200-manual/);
  await pick(page, 'parser-select-A', /pdfplumber/);
  await pick(page, 'parser-select-B', /RapidOCR/);
  await page.getByTestId('run-compare').click();

  const metrics = page.getByTestId('compare-metrics');
  await expect(metrics).toBeVisible({ timeout: 150_000 });
  await expect(metrics.locator('tr', { hasText: 'Fact survival' })).toContainText('5/7');
  await expect(metrics.locator('tr', { hasText: 'Fact survival' })).toContainText('7/7');
  const e2 = page.getByTestId('compare-facts').locator('tr', { hasText: 'E2 Low inlet' });
  await expect(e2.locator('td').nth(1)).toHaveText('✗ lost');
  await expect(e2.locator('td').nth(2)).toHaveText('✓ kept');
  await expect(page.getByTestId('diff')).toContainText('E2 Low inlet pressure');
  await expect(page.getByTestId('diff-counts')).toContainText(/\+\d+ lines only in B/);
  if (SHOTS) {
    await page.screenshot({ path: `${SHOTS}/phase2-compare.png`, fullPage: true });
    await page.getByTestId('compare-facts').scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/phase2-compare-facts.png` });
  }
});
