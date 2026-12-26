import { test, expect } from './fixtures/realServer';

test.describe('Real-backend Wine frontend controls (GE-004, SD-001, AX-001)', () => {
  test('Filter by Predicate is shown only for traversable predicates', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await page.locator('#tab-properties-btn').click();
    const filterInput = page.locator('input[aria-label="Filter properties"]');
    await expect(filterInput).toBeVisible();

    await filterInput.fill('hasColor');
    const hasColorCard = page
      .locator('.property-card')
      .filter({ has: page.locator('.property-name', { hasText: /^hasColor$/ }) });
    await expect(hasColorCard).toBeVisible();
    await hasColorCard.click();

    await page.locator('#tab-property').click();
    const inspector = page.locator('[data-testid="property-inspector"]');
    await expect(inspector.locator('.property-title')).toHaveText('hasColor');
    await expect(inspector.locator('button[aria-label="Filter by hasColor"]')).toHaveCount(0);

    await filterInput.fill('locatedIn');
    const locatedInCard = page
      .locator('.property-card')
      .filter({ has: page.locator('.property-name', { hasText: /^locatedIn$/ }) });
    await expect(locatedInCard).toBeVisible();
    await locatedInCard.click();

    await expect(inspector.locator('.property-title')).toHaveText('locatedIn');
    await expect(inspector.locator('button[aria-label="Filter by locatedIn"]')).toBeVisible();
  });

  test('search namespace filter expands prefix IRIs', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Chardonnay');
    await expect(page.locator('.entity-result-item')).toHaveCount(6);

    await page.locator('button[aria-label="Toggle search filters"]').click();
    await page.locator('select[aria-label="Select namespace filter"]').selectOption('vin:');

    await expect(page.locator('.entity-result-item')).toHaveCount(6);
  });

  test('visible graph table shows In for incoming edges on the selected winery', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Bancroft');
    const wineryItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Bancroft$/ }) });
    await expect(wineryItem).toBeVisible();
    await wineryItem.click();

    await expect(page.locator('.graph-stats')).toContainText('2 nodes');
    await expect(page.locator('.graph-stats')).toContainText('1 edges');

    await page.locator('.view-mode-btn').filter({ hasText: 'Table' }).click();
    const row = page
      .locator('.visible-graph-table-container tbody tr')
      .filter({ hasText: 'hasMaker' })
      .filter({ hasText: 'Bancroft Chardonnay' });
    await expect(row).toBeVisible();
    await expect(row.locator('.direction-label')).toHaveText('In');
  });

  test('Ctrl+K opens the command palette from the search input', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.click();
    await expect(searchInput).toBeFocused();

    await page.keyboard.press('Control+k');
    await expect(page.locator('.palette-modal')).toBeVisible();
  });

  test('property browser displays backend OBJECT_PROPERTY kind with icon and label', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await page.locator('#tab-properties-btn').click();
    const filterInput = page.locator('input[aria-label="Filter properties"]');
    await expect(filterInput).toBeVisible();

    await filterInput.fill('hasMaker');
    const card = page
      .locator('.property-card')
      .filter({ has: page.locator('.property-name', { hasText: /^hasMaker$/ }) });
    await expect(card).toBeVisible();

    const badge = card.locator('.property-kind-badge');
    await expect(badge).toHaveClass(/\bkind-object_property\b/);
    await expect(badge.locator('svg.lucide-arrow-right-left')).toBeVisible();
    await expect(badge.locator('span')).toHaveText('Object');
  });
});
