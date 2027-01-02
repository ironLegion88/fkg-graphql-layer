import { test, expect } from './fixtures/realServer';

const WINE_CLASS_IRI = 'http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#Wine';

test.describe('Real-backend Wine semantic kinds and type provenance (SM-001, SM-005, RS-009)', () => {
  test('splits asserted and inferred types on BancroftChardonnay and classifies Wine as OWL_CLASS', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Bancroft');
    const bancroftItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Bancroft Chardonnay$/ }) });
    await expect(bancroftItem).toBeVisible();
    await bancroftItem.click();

    const resourceInspector = page.locator('[data-testid="resource-inspector"]');
    await expect(resourceInspector).toBeVisible();
    await expect(resourceInspector.locator('.resource-kind-badge')).toContainText(
      'NAMED_INDIVIDUAL',
    );

    const assertedTypes = resourceInspector.locator('[data-testid="asserted-type"]');
    await expect(assertedTypes).toHaveCount(1);
    await expect(assertedTypes.first()).toContainText('Chardonnay');

    const inferredTypes = resourceInspector.locator('[data-testid="inferred-type"]');
    await expect(inferredTypes).toHaveCount(3);
    await expect(inferredTypes.filter({ hasText: 'ConsumableThing' })).toHaveCount(1);
    await expect(inferredTypes.filter({ hasText: 'PotableLiquid' })).toHaveCount(1);
    await expect(inferredTypes.filter({ hasText: 'Wine' })).toHaveCount(1);

    await expect(resourceInspector).toContainText('urn:fkg:graph:asserted');
    await expect(resourceInspector).toContainText('urn:fkg:graph:labels');
    await expect(resourceInspector).toContainText('urn:fkg:graph:inferred');
    await expect(resourceInspector.locator('.meta-chip', { hasText: 'build:' })).toBeVisible();

    await page.locator('#tab-classes-btn').click();
    await expect(page.locator('#tab-classes-panel')).toBeVisible();
    await page.getByLabel('Filter classes by name').fill('wine');
    const wineClassBtn = page.locator(`.tree-label-btn[title$="(${WINE_CLASS_IRI})"]`).first();
    await expect(wineClassBtn).toBeVisible();
    await wineClassBtn.click();

    await expect(page.locator('#tab-class')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('[data-testid="class-inspector"]')).toBeVisible();

    await page.locator('#tab-resource').click();
    await expect(resourceInspector).toBeVisible();
    await expect(resourceInspector.locator('.resource-kind-badge')).toContainText('OWL_CLASS');
  });
});
