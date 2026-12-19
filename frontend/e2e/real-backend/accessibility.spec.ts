import type { Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './fixtures/realServer';

async function expectNoSeriousOrCriticalAxeViolations(page: Page, contextLabel: string) {
  const results = await new AxeBuilder({ page }).analyze();
  const violations = results.violations.filter(
    (v) => v.impact === 'critical' || v.impact === 'serious',
  );
  expect(violations, `Axe serious/critical violations in ${contextLabel}`).toEqual([]);
}

async function openSonomaAndProvenance(page: Page) {
  const searchInput = page.locator('input[type="search"]');
  await searchInput.fill('SonomaRegion');
  const sonomaItem = page
    .locator('.entity-result-item')
    .filter({ has: page.locator('.entity-result-label', { hasText: /^Sonoma Region$/ }) });
  await expect(sonomaItem).toBeVisible();
  await sonomaItem.click();

  await expect(page.locator('.graph-stats')).toContainText('10 nodes');
  await expect(page.locator('.graph-stats')).toContainText('10 edges');

  const outgoingAdjacentRow = page
    .locator('.relationship-table tbody tr')
    .filter({ has: page.locator('.direction-badge[title="Outgoing"]') })
    .filter({ hasText: 'adjacentRegion' })
    .filter({ hasText: 'Mendocino Region' });
  await expect(outgoingAdjacentRow).toBeVisible();
  await outgoingAdjacentRow.locator('td').nth(1).locator('button').click();

  const provenancePanel = page.locator('[data-testid="provenance-panel"]');
  await expect(provenancePanel).toBeVisible();
  return provenancePanel;
}

test.describe('Real-backend Wine accessibility & focus-trap checks (C13)', () => {
  test('axe-core serious+critical audit passes across all explorer states', async ({ page }) => {
    await page.setViewportSize({ width: 1400, height: 900 });
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');
    await expectNoSeriousOrCriticalAxeViolations(page, 'initial 1400x900');

    const provenancePanel = await openSonomaAndProvenance(page);
    await expectNoSeriousOrCriticalAxeViolations(page, 'expanded SonomaRegion + Provenance');

    await provenancePanel.locator('button.why-btn').click();
    const explanationPanel = page.locator('[data-testid="explanation-panel"]');
    await expect(explanationPanel).toBeVisible();
    await expect(explanationPanel.locator('[data-testid="proof-unavailable"]')).toBeVisible();
    await expectNoSeriousOrCriticalAxeViolations(page, 'ExplanationPanel');
    await page.keyboard.press('Escape');
    await expect(explanationPanel).toBeHidden();

    await page.locator('.view-mode-btn').filter({ hasText: 'Table' }).click();
    await expect(page.locator('.visible-graph-table-container')).toBeVisible();
    await expectNoSeriousOrCriticalAxeViolations(page, 'whole-graph Table view');

    await page.locator('.command-palette-trigger').click();
    await expect(page.locator('.palette-modal')).toBeVisible();
    await expectNoSeriousOrCriticalAxeViolations(page, 'CommandPalette open');
    await page.keyboard.press('Escape');
    await expect(page.locator('.palette-modal')).toBeHidden();

    await page.locator('.session-header-trigger').click();
    const sessionModal = page.locator('.session-modal-container');
    await expect(sessionModal).toBeVisible();
    await expectNoSeriousOrCriticalAxeViolations(page, 'SessionManager Save tab');

    await sessionModal.locator('.session-tab-btn', { hasText: 'Restore & Import' }).click();
    await expectNoSeriousOrCriticalAxeViolations(page, 'SessionManager Restore tab');

    await sessionModal.locator('.session-tab-btn', { hasText: 'Share & Deep Link' }).click();
    await expectNoSeriousOrCriticalAxeViolations(page, 'SessionManager Share tab');
    await page.keyboard.press('Escape');
    await expect(sessionModal).toBeHidden();

    await page.locator('#tab-consistency').click();
    await expect(page.locator('[data-testid="consistency-panel"]')).toBeVisible();
    await expectNoSeriousOrCriticalAxeViolations(page, 'Consistency inspector tab');

    await page.locator('#tab-classes-btn').click();
    const wineClassBtn = page
      .locator('.tree-label-btn')
      .filter({ has: page.locator('.class-label-text', { hasText: /^Wine$/ }) })
      .first();
    await expect(wineClassBtn).toBeVisible();
    await wineClassBtn.click();
    await page.locator('#tab-class').click();
    await expect(page.locator('[data-testid="class-inspector"]')).toBeVisible();
    await expectNoSeriousOrCriticalAxeViolations(page, 'Class inspector tab');

    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');
    await expectNoSeriousOrCriticalAxeViolations(page, 'mobile 375x812');
  });

  test('ExplanationPanel traps keyboard focus and restores focus on Escape', async ({ page }) => {
    await page.setViewportSize({ width: 1400, height: 900 });
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const provenancePanel = await openSonomaAndProvenance(page);
    const whyButton = provenancePanel.locator('button.why-btn');
    await whyButton.click();

    const explanationPanel = page.locator('[data-testid="explanation-panel"]');
    await expect(explanationPanel).toBeVisible();
    await expect(page.locator('.explanation-close-btn')).toBeFocused();

    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Tab');
      const inside = await page.evaluate(() =>
        Boolean(document.activeElement?.closest('.explanation-slideover')),
      );
      expect(inside, `Tab step ${i + 1} escaped .explanation-slideover`).toBe(true);
    }

    for (let i = 0; i < 4; i++) {
      await page.keyboard.press('Shift+Tab');
      const inside = await page.evaluate(() =>
        Boolean(document.activeElement?.closest('.explanation-slideover')),
      );
      expect(inside, `Shift+Tab step ${i + 1} escaped .explanation-slideover`).toBe(true);
    }

    await page.keyboard.press('Escape');
    await expect(explanationPanel).toBeHidden();
    await expect(whyButton).toBeFocused();
  });

  test('SessionManager traps keyboard focus, preserves input focus, and restores focus on Escape', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1400, height: 900 });
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const sessionTrigger = page.locator('.session-header-trigger');
    await sessionTrigger.click();

    const sessionModal = page.locator('.session-modal-container');
    await expect(sessionModal).toBeVisible();
    await expect(page.locator('.session-modal-close-btn')).toBeFocused();

    const nameInput = page.locator('#session-name-input');
    for (let i = 0; i < 8; i++) {
      const isNameFocused = await nameInput.evaluate((el) => document.activeElement === el);
      if (isNameFocused) break;
      await page.keyboard.press('Tab');
      const inside = await page.evaluate(() =>
        Boolean(document.activeElement?.closest('.session-modal-container')),
      );
      expect(inside, `Tab step ${i + 1} escaped .session-modal-container`).toBe(true);
    }

    await expect(nameInput).toBeFocused();
    await page.keyboard.type('Wine Check');
    await expect(nameInput).toBeFocused();
    await expect(nameInput).toHaveValue('Wine Check');

    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Tab');
      const inside = await page.evaluate(() =>
        Boolean(document.activeElement?.closest('.session-modal-container')),
      );
      expect(inside, `Cycle Tab step ${i + 1} escaped .session-modal-container`).toBe(true);
    }

    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Shift+Tab');
      const inside = await page.evaluate(() =>
        Boolean(document.activeElement?.closest('.session-modal-container')),
      );
      expect(inside, `Cycle Shift+Tab step ${i + 1} escaped .session-modal-container`).toBe(true);
    }

    await page.keyboard.press('Escape');
    await expect(sessionModal).toBeHidden();
    await expect(sessionTrigger).toBeFocused();
  });
});
