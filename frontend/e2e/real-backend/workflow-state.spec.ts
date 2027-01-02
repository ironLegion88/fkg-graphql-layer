import type { Page } from '@playwright/test';
import { test, expect } from './fixtures/realServer';

const WINE = 'http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#';

function entityIri(index: number): string {
  return `${WINE}Entity_${String(index).padStart(3, '0')}`;
}

function buildOversizedWineSession(name?: string) {
  const entities: Record<
    string,
    {
      __typename: string;
      id: string;
      label: string;
      description: string | null;
      kind: string;
    }
  > = {};
  for (let i = 1; i <= 600; i++) {
    const id = entityIri(i);
    entities[id] = {
      __typename: 'OntologyEntity',
      id,
      label: `Entity ${String(i).padStart(3, '0')}`,
      description: null,
      kind: 'Wine',
    };
  }

  const relationships: Record<
    string,
    {
      relation: string;
      source: (typeof entities)[string];
      target: (typeof entities)[string];
      predicate_iri: string;
      predicate_label: string;
      is_inferred: boolean;
      source_graph: string;
      explanation_handle: null;
    }
  > = {};

  for (let k = 0; k < 1100; k++) {
    const srcIdx = (k % 500) + 1;
    const step = Math.floor(k / 500) + 1;
    const tgtIdx = ((srcIdx - 1 + step) % 500) + 1;
    const source = entities[entityIri(srcIdx)];
    const target = entities[entityIri(tgtIdx)];
    const key = `${source.id}|locatedIn|${target.id}`;
    relationships[key] = {
      relation: 'locatedIn',
      source,
      target,
      predicate_iri: `${WINE}locatedIn`,
      predicate_label: 'locatedIn',
      is_inferred: false,
      source_graph: 'urn:fkg:graph:asserted',
      explanation_handle: null,
    };
  }

  const now = '2026-12-07T00:00:00.000Z';
  return {
    version: '1.0.0',
    profile_id: 'fkg-wine',
    build_id: null,
    created_at: now,
    updated_at: now,
    entities,
    relationships,
    selected_id: entityIri(1),
    camera: { zoom: 1, pan: { x: 0, y: 0 } },
    pinned_nodes: [],
    layout_name: 'breadthfirst',
    direction: 'BOTH',
    include_inferred: true,
    ...(name ? { name } : {}),
  };
}

function waitForExpandGraph(page: Page, iriSuffix: string) {
  return page.waitForResponse((res) => {
    if (!res.url().endsWith('/graphql')) return false;
    try {
      const body = res.request().postDataJSON() as {
        query?: string;
        variables?: { id?: string };
      } | null;
      return Boolean(
        body?.query?.includes('ExpandGraph') &&
          typeof body.variables?.id === 'string' &&
          body.variables.id.endsWith(iriSuffix),
      );
    } catch {
      return false;
    }
  });
}

test.describe('Real-backend Wine workflow state & graph budget (C1, C2)', () => {
  test('Scenario 1: overview drill-down from empty graph keeps instances and first expansion', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await page.locator('[data-testid="view-mode-overview-btn"]').click();
    await expect(page.locator('[data-testid="cosmos-overview"]')).toBeVisible();

    const wineryPill = page
      .locator('button.cluster-pill')
      .filter({ has: page.locator('.pill-name', { hasText: /^Winery$/ }) });
    await expect(wineryPill).toBeVisible();
    await expect(wineryPill.locator('.pill-count')).toHaveText('43');

    await wineryPill.click();
    await expect(page.locator('[data-testid="cosmos-selected-cluster"]')).toBeVisible();

    const expandClosPromise = waitForExpandGraph(page, '#ClosDeLaPoussie');
    await page.locator('[data-testid="drilldown-button"]').click();

    await expect(page.locator('[data-testid="back-to-overview-btn"]')).toBeVisible();
    await expandClosPromise;
    await page.waitForTimeout(400);

    await expect(page.locator('.overview-breadcrumb-bar')).toContainText(
      'Class: Winery (43 instances)',
    );
    await expect(page.locator('.graph-stats')).toContainText('44 nodes');
    await expect(page.locator('.graph-stats')).toContainText('1 edges');
    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Clos De La Poussie',
    );
  });

  test('Scenario 2: overview drill-down from non-empty graph replaces prior subgraph cleanly', async ({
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

    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(page.locator('.graph-stats')).toContainText('2 edges');

    await page.locator('[data-testid="view-mode-overview-btn"]').click();
    const wineryPill = page
      .locator('button.cluster-pill')
      .filter({ has: page.locator('.pill-name', { hasText: /^Winery$/ }) });
    await wineryPill.click();

    const expandClosPromise = waitForExpandGraph(page, '#ClosDeLaPoussie');
    await page.locator('[data-testid="drilldown-button"]').click();

    await expect(page.locator('[data-testid="back-to-overview-btn"]')).toBeVisible();
    await expandClosPromise;
    await page.waitForTimeout(400);

    await expect(page.locator('.graph-stats')).toContainText('44 nodes');
    await expect(page.locator('.graph-stats')).toContainText('1 edges');
    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Clos De La Poussie',
    );

    await page.locator('.view-mode-btn').filter({ hasText: 'Table' }).click();
    await expect(page.locator('.visible-graph-table-container')).toBeVisible();
    await expect(page.locator('.visible-graph-table-container')).not.toContainText(
      'Bancroft Chardonnay',
    );
  });

  test('Scenario 3: select-then-undo preserves selected entity and redo restores neighbors', async ({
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

    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(page.locator('.graph-stats')).toContainText('2 edges');

    await page.locator('button[aria-label="Undo last expansion"]').click();
    await expect(page.locator('.graph-stats')).toContainText('1 nodes');
    await expect(page.locator('.graph-stats')).toContainText('0 edges');
    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Bancroft Chardonnay',
    );

    await page.locator('button[aria-label="Redo expansion"]').click();
    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(page.locator('.graph-stats')).toContainText('2 edges');
  });

  test('Scenario 4: quick successive selections drop delayed prior expansion response', async ({
    page,
  }) => {
    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Region');

    const alsaceItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Alsace Region$/ }) });
    const arroyoItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Arroyo Grande Region$/ }) });
    await expect(alsaceItem).toBeVisible();
    await expect(arroyoItem).toBeVisible();

    await page.route('**/graphql', async (route) => {
      const postData = route.request().postDataJSON() as {
        query?: string;
        variables?: { id?: string };
      } | null;
      if (
        postData?.query?.includes('ExpandGraph') &&
        typeof postData.variables?.id === 'string' &&
        postData.variables.id.endsWith('#AlsaceRegion')
      ) {
        await new Promise((resolve) => setTimeout(resolve, 600));
      }
      try {
        await route.continue();
      } catch {
        // Delayed route may be aborted after AbortController cancellation
      }
    });

    const arroyoExpandPromise = waitForExpandGraph(page, '#ArroyoGrandeRegion');
    await alsaceItem.click();
    await page.waitForTimeout(30);
    await arroyoItem.click();
    await arroyoExpandPromise;
    await page.waitForTimeout(800);

    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Arroyo Grande Region',
    );
    await expect(page.locator('.graph-stats')).toContainText('5 nodes');
    await expect(page.locator('.graph-stats')).toContainText('3 edges');

    const relTable = page.locator('.relationship-table');
    await expect(relTable.locator('tbody tr')).toHaveCount(3);
    await expect(relTable).toContainText('California Region');
    await expect(relTable).toContainText('Saucelito Canyon Zinfandel');
    await expect(relTable).toContainText('Saucelito Canyon Zinfandel1998');
    await expect(relTable).not.toContainText('French Region');
  });

  test('Scenario 5: shared deep link enforces 500-node budget and keeps valid selection', async ({
    page,
  }) => {
    const priorIri = `${WINE}FormanChardonnay`;
    const now = '2026-12-07T00:00:00.000Z';
    const priorSession = {
      version: '1.0.0',
      profile_id: 'fkg-wine',
      build_id: null,
      created_at: now,
      updated_at: now,
      entities: {
        [priorIri]: {
          __typename: 'OntologyEntity',
          id: priorIri,
          label: 'Forman Chardonnay',
          description: null,
          kind: 'Wine',
        },
      },
      relationships: {},
      selected_id: priorIri,
      camera: { zoom: 1, pan: { x: 0, y: 0 } },
      pinned_nodes: [],
      layout_name: 'breadthfirst',
      direction: 'BOTH',
      include_inferred: true,
    };
    await page.addInitScript(
      ({ key, payload }) => {
        window.localStorage.setItem(key, payload);
      },
      { key: 'fkg_explorer_session', payload: JSON.stringify(priorSession) },
    );

    const iris: string[] = [`${WINE}BancroftChardonnay`];
    for (let i = 2; i <= 600; i++) {
      iris.push(entityIri(i));
    }
    const selectedIri = entityIri(550);
    const hash = `#entities=${encodeURIComponent(iris.join(','))}&selected=${encodeURIComponent(selectedIri)}`;

    await page.goto(`/${hash}`);
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await expect(page.locator('.graph-stats')).toContainText('500 nodes');
    await expect(page.locator('.graph-stats')).toContainText('0 edges');
    await expect(page.locator('.graph-notice')).toContainText('500');
    await expect(page.locator('.graph-notice')).toContainText('limit reached');

    const announcer = page.locator('[data-testid="graph-summary-announcer"]');
    await expect(announcer).toContainText('Selected entity: BancroftChardonnay.');
    await expect(announcer).not.toContainText('Entity_550');
    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Bancroft Chardonnay',
    );

    expect(new URL(page.url()).hash).toBe('');

    await page.waitForTimeout(2500);
    const storedAfterLink = await page.evaluate(() => {
      const raw = window.localStorage.getItem('fkg_explorer_session');
      return raw ? (JSON.parse(raw) as { entities?: Record<string, unknown> }) : null;
    });
    expect(Object.keys(storedAfterLink?.entities ?? {})).toEqual([priorIri]);
  });

  test('Scenario 6: startup auto-restore enforces 500/1000 visible graph budget', async ({
    page,
  }) => {
    const oversized = buildOversizedWineSession();
    await page.addInitScript(
      ({ key, payload }) => {
        window.localStorage.setItem(key, payload);
      },
      { key: 'fkg_explorer_session', payload: JSON.stringify(oversized) },
    );

    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await expect(page.locator('.graph-stats')).toContainText('500 nodes');
    await expect(page.locator('.graph-stats')).toContainText('1000 edges');
    await expect(page.locator('.graph-notice')).toContainText('limit reached');
  });

  test('Scenario 7: manual SessionManager restore enforces 500/1000 visible graph budget', async ({
    page,
  }) => {
    const oversized = buildOversizedWineSession('Oversized Wine Session');
    await page.addInitScript(
      ({ key, payload }) => {
        window.localStorage.setItem(key, payload);
      },
      { key: 'fkg_explorer_saved_sessions', payload: JSON.stringify([oversized]) },
    );

    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await page.locator('.session-header-trigger').click();
    await expect(page.locator('.session-modal-container')).toBeVisible();
    await page.locator('.session-tab-btn', { hasText: 'Restore & Import' }).click();

    const savedRow = page
      .locator('.session-saved-item')
      .filter({ hasText: 'Oversized Wine Session' });
    await expect(savedRow).toBeVisible();
    await savedRow.locator('button', { hasText: 'Load' }).click();

    await page.locator('button.session-btn-primary', { hasText: 'Restore Full Session' }).click();

    await expect(page.locator('.graph-stats')).toContainText('500 nodes');
    await expect(page.locator('.graph-stats')).toContainText('1000 edges');
    await expect(page.locator('.graph-notice')).toContainText('limit reached');
  });
});
