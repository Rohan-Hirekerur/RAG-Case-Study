import { expect, test } from '@playwright/test';
import path from 'node:path';

// Phase 1 acceptance: upload → live ingest → ask → one panel per stage. The demo: the naive
// pipeline gets a table question wrong because pypdf loses the table's structure.

const SHOTS = process.env['SHOTS_DIR'];

test('upload a PDF, see it listed, then remove it', async ({ page }) => {
  await page.goto('/inspector');
  const pdf = path.resolve(__dirname, '../../samples/documents/aquapure-x200-manual.pdf');
  await page.locator('input[type=file]').setInputFiles(pdf);
  const row = page.locator('.docs li', { hasText: 'aquapure-x200-manual.pdf' });
  await expect(row).toContainText('5 pages');
  await row.getByRole('button', { name: /Remove/ }).click();
  await expect(row).toHaveCount(0);
});

test('naive RAG gets the finance table question wrong, and the Inspector shows why', async ({
  page,
}) => {
  test.setTimeout(420_000); // an uncached answer from CPU-only Ollama can take minutes
  await page.goto('/inspector');

  const finance = page.locator('.sample', { hasText: 'Annual Report' });
  await finance.getByRole('button').click();
  await expect(page.locator('.docs li.selected')).toContainText('halcyon-annual-report-2025.pdf');

  await page.getByRole('button', { name: /^Ingest/ }).click();
  for (const stage of ['load-parse', 'chunk', 'embed', 'index']) {
    await expect(page.locator(`mat-expansion-panel[data-stage="${stage}"]`)).toHaveAttribute(
      'data-status',
      'done',
      { timeout: 120_000 },
    );
  }

  // The document list reloads when the ingest run completes; wait for that re-render.
  await expect(page.locator('.docs li.selected')).toContainText('ingested');

  // Open the select from the keyboard (the floating label overlaps the trigger for the mouse),
  // and retry the whole pick in case a late re-render closes the panel.
  const question = page.getByRole('textbox', { name: 'Question' });
  await expect(async () => {
    await page.getByRole('combobox', { name: 'Golden question' }).focus();
    await page.keyboard.press('Enter');
    await page
      .getByRole('option', { name: /operating margin of the Cloud Services/ })
      .click({ timeout: 2_000 });
    await expect(question).toHaveValue(/Cloud Services segment in FY2025/, { timeout: 1_000 });
  }).toPass({ timeout: 30_000 });
  await page.getByRole('button', { name: 'Ask', exact: true }).click();

  const evaluate = page.locator('mat-expansion-panel[data-stage="evaluate"]');
  await expect(evaluate).toHaveAttribute('data-status', 'done', { timeout: 400_000 });

  // Every one of the 12 stages ran or explains why it was skipped.
  await expect(page.locator('mat-expansion-panel[data-status="done"]')).toHaveCount(9);
  await expect(page.locator('mat-expansion-panel[data-status="skipped"]')).toHaveCount(3);

  // The evidence row never existed in pypdf's text, so retrieval could not find it.
  await expect(evaluate.locator('.metric').first()).toContainText('0%');
  await expect(evaluate.locator('.lost')).toContainText('1. Load & Parse');
  const answer = await page.locator('[data-stage="generate"] .answer').innerText();
  console.log(`Naive answer: ${answer}`);

  // Clicking a citation opens the context panel at that source.
  await page.locator('[data-stage="cite"] .chip').first().click();
  await expect(page.locator('[data-stage="context"] li.selected')).toBeVisible();

  if (SHOTS) {
    await page.locator('[data-stage="load-parse"] mat-expansion-panel-header').click();
    await page.screenshot({ path: `${SHOTS}/inspector-full.png`, fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: `${SHOTS}/inspector-phone.png`, fullPage: false });
  }
});
