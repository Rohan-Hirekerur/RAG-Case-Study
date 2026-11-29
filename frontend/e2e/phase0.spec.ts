import { expect, test } from '@playwright/test';

// Phase 0 acceptance: shell, Learn content, providers (Ollama discovered) and a live demo run.

test('overview shows the 12-stage RAG map', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    'Retrieval-Augmented Generation',
  );
  await expect(page.locator('.stage-card')).toHaveCount(12);
  await expect(page.locator('.strip__chip')).toHaveCount(12);
  await expect(page.locator('.dep[data-ok="true"]')).toHaveCount(3); // API, Chroma, Ollama
});

test('a stage lab renders its Learn content and navigates to the next stage', async ({ page }) => {
  // The first stage whose labs haven't been built yet (update as phases land).
  await page.goto('/labs/embed');
  await expect(page.getByRole('heading', { level: 1, name: 'Embed' })).toBeVisible();
  await expect(page.locator('.prose')).toContainText('Domain vocabulary');
  await page.getByRole('tab', { name: 'Playground' }).click();
  await expect(page.getByText('Arrives in Phase 4')).toBeVisible();
  await page.getByRole('link', { name: '4. Index' }).last().click();
  await expect(page).toHaveURL(/\/labs\/index$/);
});

test('providers page discovers the local Ollama models', async ({ page }) => {
  await page.goto('/settings/providers');
  const ollama = page.locator('.provider', { hasText: 'Ollama (local)' });
  await expect(ollama.locator('.state')).toHaveText('Ready');
  await expect(
    ollama.locator('.model[data-available="true"]', { hasText: 'gemma4:e4b' }),
  ).toBeVisible();
  await expect(page.locator('.provider', { hasText: 'Groq' }).locator('.state')).toHaveText(
    'Not configured',
  );
});

test('a demo run streams live events to completion', async ({ page }) => {
  await page.goto('/settings/developer');
  await expect(page.locator('app-schema-form mat-slider').first()).toBeVisible();
  await page.getByRole('button', { name: 'Start run' }).click();
  await expect(page.locator('.pill')).toHaveText('Running');
  await expect(page.locator('.pill')).toHaveText('Completed', { timeout: 30_000 });
  await expect(page.locator('.stage[data-status="done"]')).toHaveCount(4);
  await expect(page.locator('.answer__text')).toContainText('simulated answer');
});
