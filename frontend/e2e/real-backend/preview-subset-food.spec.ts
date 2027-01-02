import type { Page } from '@playwright/test';
import { test, expect } from './fixtures/foodServer';

function waitForCursorExpandGraph(page: Page, iriSuffix: string) {
  return page.waitForResponse(
    (res) => {
      if (!res.url().endsWith('/graphql')) return false;
      try {
        const body = res.request().postDataJSON() as {
          query?: string;
          variables?: {
            id?: string;
            cursor?: string | null;
          };
        } | null;
        return Boolean(
          body?.query?.includes('ExpandGraph') &&
            typeof body.variables?.id === 'string' &&
            body.variables.id.endsWith(iriSuffix) &&
            typeof body.variables?.cursor === 'string' &&
            body.variables.cursor.length > 0,
        );
      } catch {
        return false;
      }
    },
    { timeout: 10000 },
  );
}

async function openPreviewHubDialog(page: Page) {
  await page.goto('/');
  await expect(page.locator('.ontology-title')).toContainText('Indian Food Knowledge Graph');

  const searchInput = page.locator('input[type="search"]');
  await searchInput.fill('Preview Entry Recipe');
  const entryItem = page.locator('.entity-result-item').filter({
    has: page.locator('.entity-result-label', { hasText: /^Preview Entry Recipe$/ }),
  });
  await expect(entryItem).toBeVisible();
  await entryItem.click();

  await expect(page.locator('.graph-stats')).toContainText('2 nodes');
  await expect(page.locator('.graph-stats')).toContainText('1 edges');

  await page
    .locator('.relationship-table tbody tr')
    .filter({ hasText: 'Preview Hub Cuisine' })
    .locator('td')
    .nth(2)
    .locator('button')
    .click();
  await expect(page.locator('.resource-header .resource-title')).toContainText(
    'Preview Hub Cuisine',
  );

  const primaryAction = page.locator('button.primary-action');
  await expect(primaryAction).toHaveText('Expand');

  await primaryAction.click();
  const previewDialog = page.locator('[role="dialog"]').filter({ hasText: 'Preview Hub Cuisine' });
  await expect(previewDialog).toBeVisible();
  await expect(
    previewDialog.locator('input[aria-label="Expand hasCuisine (incoming): 60 connections"]'),
  ).toBeVisible();
  await expect(
    previewDialog.locator('input[aria-label="Expand pairsWellWith (incoming): 2 connections"]'),
  ).toBeVisible();
  await expect(
    previewDialog.locator('input[aria-label="Expand pairsWellWith (outgoing): 3 connections"]'),
  ).toBeVisible();

  return { previewDialog, primaryAction };
}

test.describe('Real-backend Food preview subset confirmation & Load more (GE-004, GE-006)', () => {
  test('single-group subset confirmation continues via Load more without changing filters', async ({
    page,
  }) => {
    const { previewDialog, primaryAction } = await openPreviewHubDialog(page);

    await previewDialog
      .locator('input[aria-label="Expand pairsWellWith (incoming): 2 connections"]')
      .uncheck();
    await previewDialog
      .locator('input[aria-label="Expand pairsWellWith (outgoing): 3 connections"]')
      .uncheck();

    await previewDialog.locator('button.dialog-btn.primary', { hasText: 'Expand Selected' }).click();
    await expect(previewDialog).toBeHidden();

    await expect(page.locator('.graph-stats')).toContainText('52 nodes');
    await expect(page.locator('.graph-stats')).toContainText('51 edges');

    const directionGroup = page.locator('[role="group"][aria-label="Relationship direction"]');
    const hasCuisineCheckbox = page
      .locator('fieldset.relation-filters label')
      .filter({ hasText: /^hasCuisine$/ })
      .locator('input[type="checkbox"]');
    const pairsWellWithCheckbox = page
      .locator('fieldset.relation-filters label')
      .filter({ hasText: /^pairsWellWith$/ })
      .locator('input[type="checkbox"]');

    await expect(directionGroup.locator('button', { hasText: /^Both$/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(hasCuisineCheckbox).not.toBeChecked();
    await expect(pairsWellWithCheckbox).not.toBeChecked();
    await expect(primaryAction).toHaveText('Load more');

    const page2Promise = waitForCursorExpandGraph(page, '#Cuisine_Preview_Hub');
    await primaryAction.click();
    const page2Res = await page2Promise;
    const page2Json = (await page2Res.json()) as {
      data?: {
        expand_graph?: {
          page_info?: { truncated: boolean; next_cursor: string | null };
        };
      };
    };
    expect(page2Json.data?.expand_graph?.page_info?.truncated).toBe(false);
    expect(page2Json.data?.expand_graph?.page_info?.next_cursor).toBeNull();

    await expect(page.locator('.graph-stats')).toContainText('61 nodes');
    await expect(page.locator('.graph-stats')).toContainText('60 edges');
    await expect(primaryAction).toHaveText('Expand');
  });

  test('mixed-direction subset confirmation continues via Load more without changing filters', async ({
    page,
  }) => {
    const { previewDialog, primaryAction } = await openPreviewHubDialog(page);

    // Leave pairsWellWith (incoming) unchecked while selecting hasCuisine (incoming)
    // and pairsWellWith (outgoing), exercising the multi-bucket confirmation path.
    await previewDialog
      .locator('input[aria-label="Expand pairsWellWith (incoming): 2 connections"]')
      .uncheck();

    await previewDialog.locator('button.dialog-btn.primary', { hasText: 'Expand Selected' }).click();
    await expect(previewDialog).toBeHidden();

    await expect(page.locator('.graph-stats')).toContainText('55 nodes');
    await expect(page.locator('.graph-stats')).toContainText('54 edges');
    await expect(page.locator('.graph-notice')).toContainText(
      'More relationships are available for this entity.',
    );

    const directionGroup = page.locator('[role="group"][aria-label="Relationship direction"]');
    const hasCuisineCheckbox = page
      .locator('fieldset.relation-filters label')
      .filter({ hasText: /^hasCuisine$/ })
      .locator('input[type="checkbox"]');
    const pairsWellWithCheckbox = page
      .locator('fieldset.relation-filters label')
      .filter({ hasText: /^pairsWellWith$/ })
      .locator('input[type="checkbox"]');

    await expect(directionGroup.locator('button', { hasText: /^Both$/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(hasCuisineCheckbox).not.toBeChecked();
    await expect(pairsWellWithCheckbox).not.toBeChecked();
    await expect(primaryAction).toHaveText('Load more');

    const page2Promise = waitForCursorExpandGraph(page, '#Cuisine_Preview_Hub');
    await primaryAction.click();
    const page2Res = await page2Promise;
    const page2Json = (await page2Res.json()) as {
      data?: {
        expand_graph?: {
          page_info?: { truncated: boolean; next_cursor: string | null };
        };
      };
    };
    expect(page2Json.data?.expand_graph?.page_info?.truncated).toBe(false);
    expect(page2Json.data?.expand_graph?.page_info?.next_cursor).toBeNull();

    await expect(page.locator('.graph-stats')).toContainText('64 nodes');
    await expect(page.locator('.graph-stats')).toContainText('63 edges');
    await expect(primaryAction).toHaveText('Expand');
  });

  test('mixed-direction subset confirmation creates a single undo entry', async ({ page }) => {
    const { previewDialog } = await openPreviewHubDialog(page);

    await previewDialog
      .locator('input[aria-label="Expand pairsWellWith (incoming): 2 connections"]')
      .uncheck();

    await previewDialog.locator('button.dialog-btn.primary', { hasText: 'Expand Selected' }).click();
    await expect(previewDialog).toBeHidden();

    await expect(page.locator('.graph-stats')).toContainText('55 nodes');
    await expect(page.locator('.graph-stats')).toContainText('54 edges');

    await page.locator('button[aria-label="Undo last expansion"]').click();

    await expect(page.locator('.graph-stats')).toContainText('2 nodes');
    await expect(page.locator('.graph-stats')).toContainText('1 edges');
  });
});
