import { expect, test } from '@playwright/test';
import { expectNoAxeViolations, expectNoHorizontalScroll, openSection } from './helpers';

test('[OV-01] [CFG-01] [A11Y-02] [RUN-01] [OV-02] [OV-04] [HIS-01] [EVA-01] [EVA-02] orderly checkout', async ({ page }, testInfo) => {
  await page.goto('/');
  await expect(page.getByText('No queue selected')).toBeVisible();
  await openSection(page, 'Queue setup');
  await expect(page.getByRole('combobox', { name: 'Detector', exact: true })).toHaveValue('motion');
  await expect(page.getByRole('combobox', { name: 'Tracker', exact: true })).toBeHidden();
  await page.getByText('Advanced settings', { exact: true }).press('Enter');
  await expect(page.getByRole('combobox', { name: 'Tracker', exact: true })).toHaveValue('bytetrack');
  await page.getByLabel('Queue name').fill('Orderly QA');
  await page.getByRole('combobox', { name: 'Detector', exact: true }).selectOption('frozen');
  const vertex = page.getByRole('group', { name: 'Vertex 1' });
  await vertex.getByRole('spinbutton', { name: 'X (%)' }).focus();
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('Tab');
  await page.getByRole('button', { name: 'Add after' }).first().focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('group', { name: 'Vertex 5' })).toBeVisible();
  await page.getByRole('button', { name: 'Remove' }).nth(1).focus();
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'Save queue' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Monitor', level: 1 })).toBeVisible();
  await page.getByLabel('Playback speed').selectOption('4');
  await page.getByRole('button', { name: 'Start counting' }).click();
  await page.getByRole('button', { name: 'Pause picture' }).click();
  const held = await page.getByAltText('Synthetic clip preview with queue outline and detection boxes').getAttribute('src');
  await expect(page.getByText('Clip complete', { exact: true })).toBeVisible({ timeout: 12_000 });
  await expect(page.getByAltText('Synthetic clip preview with queue outline and detection boxes')).toHaveAttribute('src', held ?? '');
  await page.getByRole('button', { name: 'Resume picture' }).click();
  await expect(page.getByText(/Last usable frame: .*UTC/)).toBeVisible();
  await expect(page.getByText('Estimated reached till')).toBeVisible();
  const overlayRegion = page.getByRole('region', { name: 'Overlay playback' });
  await expect(overlayRegion).toBeVisible();
  await overlayRegion.getByRole('button', { name: 'Forward 0.5 s' }).click();
  await expect(overlayRegion.locator('canvas')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('monitor.png'), fullPage: true });
  await openSection(page, 'History');
  await expect(page.getByRole('table')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Download aggregate CSV' })).toBeVisible();
  await openSection(page, 'Evaluation');
  await expect(page.getByRole('heading', { name: 'Real-world test-split evaluation' })).toBeVisible();
  await expect(page.getByRole('table', { name: 'Real-world detector and tracker benchmark matrix' })).toBeVisible();
  await expect(page.getByRole('table', { name: 'Synthetic regression fixtures (not real-world accuracy)' })).toBeVisible();
  await expect(page.getByText('Scripted events', { exact: true })).toBeVisible();
  const failureImages = page.locator('.failure-card img');
  await expect(failureImages).toHaveCount(4);
  for (const image of await failureImages.all()) {
    await image.scrollIntoViewIfNeeded();
    await expect.poll(() => image.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth > 0)).toBe(true);
  }
  await page.getByLabel('Time into clip').fill('2');
  await page.getByLabel('Reason').fill('Reviewed against the sample');
  await page.getByRole('button', { name: 'Save annotation' }).click();
  await expect(page.getByText(/Revision 1.*Reviewed against the sample/)).toBeVisible();
  await page.getByRole('button', { name: 'Revise annotation' }).click();
  await page.getByLabel('Reason').fill('Clarified on second review');
  await page.getByRole('button', { name: 'Save revision' }).click();
  await expect(page.getByText(/Revision 2.*Clarified/)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('evaluation.png'), fullPage: true });
});

for (const width of [320, 390, 768, 1440]) {
  test(`[A11Y-01] reflow and accessibility at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/');
    await openSection(page, 'Queue setup');
    await expect(page.getByLabel('Queue name')).toBeVisible();
    await expectNoHorizontalScroll(page);
    await expectNoAxeViolations(page);
    if (width === 1440) await page.screenshot({ path: testInfo.outputPath('queue-setup.png'), fullPage: true });
  });
}

test('[A11Y-01] dark mode and 200 percent text', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.setViewportSize({ width: 390, height: 900 });
  await page.goto('/');
  await openSection(page, 'Queue setup');
  await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
  await expectNoHorizontalScroll(page);
  await expectNoAxeViolations(page);
});
