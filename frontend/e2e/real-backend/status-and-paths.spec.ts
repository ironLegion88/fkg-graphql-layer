import { test, expect } from './fixtures/realServer';

test.describe('Real-backend Wine status, provenance, and path steps (C5)', () => {
  test('Scenario 8: Consistency panel reports honest unknown consistency on rdfs-wine-parity build', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await page.locator('#tab-consistency').click();
    const panel = page.locator('[data-testid="consistency-panel"]');
    await expect(panel).toBeVisible();

    const statusCard = page.locator('[data-testid="consistency-status-card"]');
    await expect(statusCard).toContainText(/unknown/i);
    await expect(statusCard).not.toContainText('Ontology is Consistent');

    await expect(panel).toContainText('3,648');
    await expect(panel).toContainText('791');
    await expect(panel).toContainText('rdfs-wine-parity');
    await expect(panel).toContainText('completed');
    await expect(panel).not.toContainText(/hermit/i);

    const validationRow = panel.locator('.info-row').filter({ hasText: 'Validation Summary:' });
    await expect(validationRow).toContainText('unknown');
    await expect(validationRow).not.toContainText('Passed');

    await expect(page.locator('[data-testid="no-unsatisfiable-classes"]')).not.toContainText(
      'All classes are satisfiable',
    );
    await expect(panel).not.toContainText('All OWL 2 constructs in profile are supported');
  });

  test('Scenario 9: Provenance and Explanation panels on inferred Wine edge report real reasoner state', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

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
    await expect(provenancePanel.locator('[data-testid="provenance-inferred"]')).toContainText(
      'Inferred Fact',
    );
    await expect(provenancePanel).toContainText('rdfs-wine-parity');
    await expect(provenancePanel).toContainText('inferred');
    await expect(provenancePanel).not.toContainText('Verified consistent');
    await expect(provenancePanel).not.toContainText(/hermit/i);

    await provenancePanel.locator('button.why-btn').click();
    const explanationPanel = page.locator('[data-testid="explanation-panel"]');
    await expect(explanationPanel).toBeVisible();
    await expect(explanationPanel.locator('[data-testid="proof-unavailable"]')).toBeVisible();
    await expect(explanationPanel).toContainText('UNAVAILABLE');
    await expect(explanationPanel).toContainText('unknown');
    await expect(explanationPanel).not.toContainText(/hermit/i);
    await expect(explanationPanel).not.toContainText('TBox classification');
  });

  test('Scenario 10: PathBuilder and Highlight preserve INCOMING hop directions on Wine', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await page.locator('#tab-paths-btn').click();

    await page.locator('#source-entity-input').fill('USRegion');
    const sourceOption = page
      .locator('ul[aria-label="Source entity suggestions"] .autocomplete-item')
      .filter({ hasText: 'USRegion' })
      .first();
    await expect(sourceOption).toBeVisible();
    await sourceOption.click();

    await page.locator('#target-entity-input').fill('BancroftChardonnay');
    const targetOption = page
      .locator('ul[aria-label="Target entity suggestions"] .autocomplete-item')
      .filter({ hasText: 'Bancroft Chardonnay' })
      .first();
    await expect(targetOption).toBeVisible();
    await targetOption.click();

    await page.locator('button.find-path-btn').click();
    const outcome = page.locator('[data-testid="path-outcome-found"]');
    await expect(outcome).toBeVisible();
    await expect(outcome.locator('.outcome-meta')).toContainText('4 entities');
    await expect(outcome.locator('.outcome-meta')).toContainText('3 hops');

    const pills = outcome.locator('.path-sequence-flow .path-relation-pill');
    await expect(pills).toHaveCount(3);
    for (let i = 0; i < 3; i++) {
      await expect(pills.nth(i)).toHaveAttribute('data-direction', 'INCOMING');
    }

    await outcome.locator('button[aria-label="Highlight path on canvas"]').click();
    await expect(page.locator('.graph-stats')).toContainText('4 nodes');
    await expect(page.locator('.graph-stats')).toContainText('3 edges');

    const incomingCaliforniaRow = page
      .locator('.relationship-table tbody tr')
      .filter({ hasText: 'California Region' });
    await expect(incomingCaliforniaRow).toBeVisible();
    await expect(incomingCaliforniaRow.locator('.direction-badge')).toHaveAttribute(
      'title',
      'Incoming',
    );
    await expect(incomingCaliforniaRow.locator('.direction-badge')).toHaveText('←');

    await page.locator('.view-mode-btn').filter({ hasText: 'Table' }).click();
    const tableRow = page
      .locator('.visible-graph-table-container tbody tr')
      .filter({ hasText: 'California Region' })
      .filter({ hasText: 'USRegion' });
    await expect(tableRow).toBeVisible();
    await expect(tableRow.locator('td').nth(0)).toContainText('California Region');
    await expect(tableRow.locator('td').nth(2)).toContainText('USRegion');
    await expect(tableRow.locator('.asserted-cue')).toContainText('Asserted');
    await expect(tableRow.locator('.source-graph-name')).toContainText('asserted');
    await expect(tableRow.locator('.source-graph-name')).toHaveAttribute(
      'title',
      'urn:fkg:graph:asserted',
    );
  });

  test('Scenario 11: PathBuilder and Highlight preserve inferred provenance on SonomaRegion -> MendocinoRegion', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await page.locator('#tab-paths-btn').click();

    await page.locator('#source-entity-input').fill('SonomaRegion');
    const sourceOption = page
      .locator('ul[aria-label="Source entity suggestions"] .autocomplete-item')
      .filter({ hasText: 'Sonoma Region' })
      .first();
    await expect(sourceOption).toBeVisible();
    await sourceOption.click();

    await page.locator('#target-entity-input').fill('MendocinoRegion');
    const targetOption = page
      .locator('ul[aria-label="Target entity suggestions"] .autocomplete-item')
      .filter({ hasText: 'Mendocino Region' })
      .first();
    await expect(targetOption).toBeVisible();
    await targetOption.click();

    await page.locator('button.find-path-btn').click();
    const outcome = page.locator('[data-testid="path-outcome-found"]');
    await expect(outcome).toBeVisible();

    const hopPill = outcome.locator('.path-sequence-flow .path-relation-pill').first();
    await expect(hopPill).toHaveAttribute('data-direction', 'OUTGOING');
    await expect(hopPill).toHaveAttribute('data-inferred', 'true');

    await outcome.locator('button[aria-label="Highlight path on canvas"]').click();
    await page.locator('.view-mode-btn').filter({ hasText: 'Table' }).click();

    const tableRow = page
      .locator('.visible-graph-table-container tbody tr')
      .filter({ hasText: 'Sonoma Region' })
      .filter({ hasText: 'Mendocino Region' });
    await expect(tableRow).toBeVisible();
    await expect(tableRow.locator('.inferred-cue')).toContainText('Inferred');
    await expect(tableRow.locator('.source-graph-name')).toContainText('inferred');
    await expect(tableRow.locator('.source-graph-name')).toHaveAttribute(
      'title',
      'urn:fkg:graph:inferred',
    );
  });
});
