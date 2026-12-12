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
            options?: { cursor?: string | null };
          };
        } | null;
        return Boolean(
          body?.query?.includes('ExpandGraph') &&
            typeof body.variables?.id === 'string' &&
            body.variables.id.endsWith(iriSuffix) &&
            typeof body.variables.options?.cursor === 'string' &&
            body.variables.options.cursor.length > 0,
        );
      } catch {
        return false;
      }
    },
    { timeout: 10000 },
  );
}

test.describe('Real-backend Food Load more cursor pagination (C3)', () => {
  test('Festival Meal paginates page 1 -> Load more -> page 2 with exact counts', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Indian Food Knowledge Graph');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Bhatura Recipe #5');
    const recipeItem = page.locator('.entity-result-item').filter({
      has: page.locator('.entity-result-label', { hasText: /^Authentic Bhatura Recipe #5$/ }),
    });
    await expect(recipeItem).toBeVisible();
    await recipeItem.click();

    await expect(page.locator('.graph-stats')).toContainText('18 nodes');
    await expect(page.locator('.graph-stats')).toContainText('17 edges');

    await page
      .locator('.relationship-table tbody tr')
      .filter({ hasText: 'Festival Meal' })
      .locator('td')
      .nth(2)
      .locator('button')
      .click();
    await expect(page.locator('.resource-header .resource-title')).toContainText('Festival Meal');
    await expect(page.locator('.graph-stats')).toContainText('18 nodes');
    await expect(page.locator('.graph-stats')).toContainText('17 edges');

    const primaryAction = page.locator('button.primary-action');
    await expect(primaryAction).toHaveText('Expand');

    await primaryAction.click();
    const previewDialog = page.locator('[role="dialog"]').filter({ hasText: 'Festival Meal' });
    await expect(previewDialog).toBeVisible();
    await expect(previewDialog).toContainText('67');
    await expect(previewDialog).toContainText('hasMealType');
    await expect(previewDialog).toContainText('Incoming');
    await expect(previewDialog).toContainText('67 edges');

    await previewDialog.locator('button.dialog-btn.primary', { hasText: 'Expand Selected' }).click();
    await expect(previewDialog).toBeHidden();

    await expect(page.locator('.graph-stats')).toContainText('68 nodes');
    await expect(page.locator('.graph-stats')).toContainText('67 edges');
    await expect(page.locator('.graph-notice')).toContainText(
      'More relationships are available for this entity.',
    );
    await expect(primaryAction).toHaveText('Load more');

    const page2Promise = waitForCursorExpandGraph(page, '#MealType_Festival_Meal');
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

    await expect(page.locator('.graph-stats')).toContainText('84 nodes');
    await expect(page.locator('.graph-stats')).toContainText('83 edges');
    await expect(primaryAction).toHaveText('Expand');
  });

  test('Fasting Meal preserves cursor independently per filter direction', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Indian Food Knowledge Graph');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Dal Makhani Recipe #492');
    const recipeItem = page.locator('.entity-result-item').filter({
      has: page.locator('.entity-result-label', {
        hasText: /^Authentic Dal Makhani Recipe #492$/,
      }),
    });
    await expect(recipeItem).toBeVisible();
    await recipeItem.click();

    await expect(page.locator('.graph-stats')).toContainText('16 nodes');
    await expect(page.locator('.graph-stats')).toContainText('15 edges');

    await page
      .locator('.relationship-table tbody tr')
      .filter({ hasText: 'Fasting Meal' })
      .locator('td')
      .nth(2)
      .locator('button')
      .click();
    await expect(page.locator('.resource-header .resource-title')).toContainText('Fasting Meal');

    const primaryAction = page.locator('button.primary-action');
    await expect(primaryAction).toHaveText('Expand');

    await primaryAction.click();
    const previewDialog = page.locator('[role="dialog"]').filter({ hasText: 'Fasting Meal' });
    await expect(previewDialog).toBeVisible();
    await expect(previewDialog).toContainText('74');
    await previewDialog.locator('button.dialog-btn.primary', { hasText: 'Expand Selected' }).click();
    await expect(previewDialog).toBeHidden();

    await expect(page.locator('.relation-summary .eyebrow')).toHaveText('Visible connections (51)');
    await expect(page.locator('.graph-stats')).toContainText('66 nodes');
    await expect(page.locator('.graph-stats')).toContainText('65 edges');
    await expect(primaryAction).toHaveText('Load more');

    const directionGroup = page.locator('[role="group"][aria-label="Relationship direction"]');
    await directionGroup.locator('button', { hasText: /^Out$/ }).click();
    await expect(primaryAction).toHaveText('Expand');

    await directionGroup.locator('button', { hasText: /^Both$/ }).click();
    await expect(primaryAction).toHaveText('Load more');

    const page2Promise = waitForCursorExpandGraph(page, '#MealType_Fasting_Meal');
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

    await expect(page.locator('.relation-summary .eyebrow')).toHaveText('Visible connections (74)');
    await expect(page.locator('.graph-stats')).toContainText('89 nodes');
    await expect(page.locator('.graph-stats')).toContainText('88 edges');
    await expect(primaryAction).toHaveText('Expand');
  });
});
