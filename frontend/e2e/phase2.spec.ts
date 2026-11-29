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

async function useDocument(page: Page, name: RegExp, sampleButton: RegExp): Promise<void> {
  const add = page.getByRole('button', { name: sampleButton });
  if (await add.isVisible()) {
    await add.click();
  }
  await pick(page, 'lab-document', name);
}

async function parse(page: Page): Promise<void> {
  await page.getByTestId('run-parse').click();
  await expect(page.getByTestId('run-parse')).toBeEnabled({ timeout: 300_000 });
}

test('pypdf loses the finance table; pdfplumber keeps it', async ({ page }) => {
  test.setTimeout(180_000);
  await openPlayground(page);
  await useDocument(page, /halcyon-annual-report-2025/, /finance sample/);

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
