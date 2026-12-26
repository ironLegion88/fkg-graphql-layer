import { test, expect } from './fixtures/recipeServer';

const FKG = 'https://fkg-india.org/ontology/recipes#';
const RDFS_COMMENT = 'http://www.w3.org/2000/01/rdf-schema#comment';

test.describe('Real-backend recipe fixture inspector metadata (SM-004, SM-005, GE-009)', () => {
  test('displays times, servings, difficulty, external ID, source URL, and summary without duplicating rdfs:comment', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('FKG Recipes Spike');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Test Sprout Bowl');
    const recipeItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Test Sprout Bowl$/ }) });
    await expect(recipeItem).toBeVisible();
    await recipeItem.click();

    const resourceInspector = page.locator('[data-testid="resource-inspector"]');
    await expect(resourceInspector).toBeVisible();
    await expect(resourceInspector.locator('.resource-kind-badge')).toContainText(
      'NAMED_INDIVIDUAL',
    );
    await expect(resourceInspector).toContainText(
      'Test Regional; Breakfast; Vegetarian; 35 min; Serves 4; Easy',
    );

    await expect(
      resourceInspector.locator(`[data-testid="annotation-row"][data-predicate="${RDFS_COMMENT}"]`),
    ).toHaveCount(0);

    const prepRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}prepTimeMinutes"]`,
    );
    await expect(prepRow).toContainText('15');
    await expect(prepRow).toContainText('xsd:integer');

    const cookRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}cookTimeMinutes"]`,
    );
    await expect(cookRow).toContainText('20');
    await expect(cookRow).toContainText('xsd:integer');

    const totalRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}totalTimeMinutes"]`,
    );
    await expect(totalRow).toContainText('35');
    await expect(totalRow).toContainText('xsd:integer');

    const servingsRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}servings"]`,
    );
    await expect(servingsRow).toContainText('4');
    await expect(servingsRow).toContainText('xsd:string');

    const difficultyRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}difficulty"]`,
    );
    await expect(difficultyRow).toContainText('Easy');
    await expect(difficultyRow).toContainText('xsd:string');

    const externalIdRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}externalId"]`,
    );
    await expect(externalIdRow).toContainText('EX-REC-001');
    await expect(externalIdRow).toContainText('xsd:string');

    const sourceUrlRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}sourceUrl"]`,
    );
    const sourceLink = sourceUrlRow.locator(
      'a[href="https://example.org/recipes/test-sprout-bowl"]',
    );
    await expect(sourceLink).toBeVisible();
    await expect(sourceLink).toHaveAttribute('target', '_blank');
    await expect(sourceLink).toHaveAttribute('rel', 'noopener noreferrer');

    await expect(resourceInspector.locator('.meta-chip', { hasText: 'build:' })).toBeVisible();
    await expect(resourceInspector).toContainText('urn:fkg:graph:asserted');
  });

  test('displays fermentTimeMinutes on Test Oat Idli', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('FKG Recipes Spike');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Test Oat Idli');
    const recipeItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Test Oat Idli$/ }) });
    await expect(recipeItem).toBeVisible();
    await recipeItem.click();

    const resourceInspector = page.locator('[data-testid="resource-inspector"]');
    await expect(resourceInspector).toBeVisible();

    const fermentRow = resourceInspector.locator(
      `[data-testid="annotation-row"][data-predicate="${FKG}fermentTimeMinutes"]`,
    );
    await expect(fermentRow).toContainText('480');
    await expect(fermentRow).toContainText('xsd:integer');
  });
});
