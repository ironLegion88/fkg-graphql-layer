import { test, expect } from './fixtures/realServer';

interface TestCyNode {
  position(): { x: number; y: number };
  position(pos: { x: number; y: number }): void;
}

interface TestCyInstance {
  nodes(): { length: number };
  $(selector: string): { id(): string | undefined };
  getElementById(id: string): TestCyNode;
  animated(): boolean;
}

type WindowWithCy = Window & { __fkgCy?: TestCyInstance };

const WINE = 'http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#';
const BANCROFT_CHARDONNAY_IRI = `${WINE}BancroftChardonnay`;
const BANCROFT_WINERY_IRI = `${WINE}Bancroft`;
const NAPA_REGION_IRI = `${WINE}NapaRegion`;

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

  test('canvas selection tracks search and table selection', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Bancroft');
    const bancroftItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Bancroft Chardonnay$/ }) });
    await expect(bancroftItem).toBeVisible();
    await bancroftItem.click();

    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(page.locator('.graph-stats')).toContainText('2 edges');
    await expect
      .poll(() =>
        page.evaluate(() => (window as WindowWithCy).__fkgCy?.nodes().length ?? 0),
      )
      .toBe(3);

    await expect
      .poll(() =>
        page.evaluate(() => (window as WindowWithCy).__fkgCy?.$(':selected').id() ?? null),
      )
      .toBe(BANCROFT_CHARDONNAY_IRI);

    await page
      .locator('.relationship-table tbody tr')
      .filter({ hasText: 'hasMaker' })
      .locator('td')
      .nth(2)
      .locator('button')
      .click();
    await expect(page.locator('.resource-header .resource-title')).toContainText('Bancroft');

    await expect
      .poll(() =>
        page.evaluate(() => (window as WindowWithCy).__fkgCy?.$(':selected').id() ?? null),
      )
      .toBe(BANCROFT_WINERY_IRI);
  });

  test('dragged node positions survive a selection change', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Bancroft');
    const bancroftItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Bancroft Chardonnay$/ }) });
    await expect(bancroftItem).toBeVisible();
    await bancroftItem.click();

    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(page.locator('.graph-stats')).toContainText('2 edges');
    await expect
      .poll(() =>
        page.evaluate(() => (window as WindowWithCy).__fkgCy?.nodes().length ?? 0),
      )
      .toBe(3);

    // Wait for the initial 60ms layout timer and 360ms animation to settle.
    await page.waitForTimeout(600);
    await expect
      .poll(() =>
        page.evaluate(() => (window as WindowWithCy).__fkgCy?.animated() ?? null),
      )
      .toBe(false);

    const movedPos = { x: 420, y: 310 };
    const placedPos = await page.evaluate(
      ({ id, pos }) => {
        const node = (window as WindowWithCy).__fkgCy?.getElementById(id);
        node?.position(pos);
        return node?.position() ?? null;
      },
      { id: NAPA_REGION_IRI, pos: movedPos },
    );
    expect(placedPos).toEqual(movedPos);

    await page
      .locator('.relationship-table tbody tr')
      .filter({ hasText: 'hasMaker' })
      .locator('td')
      .nth(2)
      .locator('button')
      .click();
    await expect(page.locator('.resource-header .resource-title')).toContainText('Bancroft');

    // Allow any erroneous selection-triggered layout timer (60ms) and animation (360ms) to run.
    await page.waitForTimeout(600);

    const afterPos = await page.evaluate(
      (id) => (window as WindowWithCy).__fkgCy?.getElementById(id).position() ?? null,
      NAPA_REGION_IRI,
    );
    expect(afterPos).not.toBeNull();
    expect(afterPos!.x).toBeCloseTo(movedPos.x, 0);
    expect(afterPos!.y).toBeCloseTo(movedPos.y, 0);
  });

  test('reduced-motion toggle disables canvas fit animation', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Bancroft');
    const bancroftItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Bancroft Chardonnay$/ }) });
    await expect(bancroftItem).toBeVisible();
    await bancroftItem.click();

    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(page.locator('.graph-stats')).toContainText('2 edges');
    await expect
      .poll(() =>
        page.evaluate(() => (window as WindowWithCy).__fkgCy?.nodes().length ?? 0),
      )
      .toBe(3);

    await page.waitForTimeout(600);
    await expect
      .poll(() =>
        page.evaluate(() => (window as WindowWithCy).__fkgCy?.animated() ?? null),
      )
      .toBe(false);

    const toggleBtn = page.locator('button.reduced-motion-toggle-btn');
    await toggleBtn.click();
    await expect(toggleBtn).toHaveAttribute('aria-pressed', 'true');

    await page.locator('button[aria-label="Fit graph"]').click();
    const isAnimated = await page.evaluate(
      () => (window as WindowWithCy).__fkgCy?.animated() ?? null,
    );
    expect(isAnimated).toBe(false);
  });
});
