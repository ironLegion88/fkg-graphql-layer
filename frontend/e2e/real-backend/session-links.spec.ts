import { test, expect } from './fixtures/realServer';

const WINE = 'http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#';
const BANCROFT_IRI = `${WINE}BancroftChardonnay`;
const FORMAN_IRI = `${WINE}FormanChardonnay`;
const MOUNTADAM_IRI = `${WINE}MountadamChardonnay`;
const STORAGE_KEY_ACTIVE = 'fkg_explorer_session';

test.describe('Real-backend Wine sessions & deep links (SE-002, SE-003, OP-009)', () => {
  test('reload restores active graph including edges without clearing URL hash', async ({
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

    // Wait for the 2-second auto-save debounce (and the 500ms URL-hash mirror, while present).
    await page.waitForTimeout(2500);

    await page.reload();
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');

    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(page.locator('.graph-stats')).toContainText('2 edges');
    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Bancroft Chardonnay',
    );
  });

  test('opening a shared deep link does not overwrite the stored session', async ({
    page,
    context,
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

    // Wait for auto-save to persist the working session to localStorage.
    await page.waitForTimeout(2500);

    const sharedHash = `#entities=${encodeURIComponent(`${FORMAN_IRI},${MOUNTADAM_IRI}`)}`;
    const linkPage = await context.newPage();
    try {
      await linkPage.goto(`/${sharedHash}`);
      await expect(linkPage.locator('.ontology-title')).toContainText('Wine Graph Explorer');
      await expect(linkPage.locator('.graph-stats')).toContainText('2 nodes');

      // Wait longer than the 2-second auto-save debounce to verify auto-save stays suspended.
      await linkPage.waitForTimeout(2500);
    } finally {
      await linkPage.close();
    }

    const savedAfterLink = await page.evaluate((key) => {
      const raw = window.localStorage.getItem(key);
      return raw ? (JSON.parse(raw) as { entities?: Record<string, unknown> }) : null;
    }, STORAGE_KEY_ACTIVE);
    expect(Object.keys(savedAfterLink?.entities ?? {})).toContain(BANCROFT_IRI);
    expect(Object.keys(savedAfterLink?.entities ?? {})).not.toContain(FORMAN_IRI);

    const freshPage = await context.newPage();
    try {
      await freshPage.goto('/');
      await expect(freshPage.locator('.ontology-title')).toContainText('Wine Graph Explorer');
      await expect(freshPage.locator('.graph-stats')).toContainText('3 nodes');
      await expect(freshPage.locator('.graph-stats')).toContainText('2 edges');
      await expect(freshPage.locator('.resource-header .resource-title')).toContainText(
        'Bancroft Chardonnay',
      );
    } finally {
      await freshPage.close();
    }
  });

  test('deep link is read once and cleared from the address bar', async ({ page }) => {
    const hash = `#entities=${encodeURIComponent(BANCROFT_IRI)}`;
    await page.goto(`/${hash}`);
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');
    await expect(page.locator('.graph-stats')).toContainText('1 nodes');

    expect(new URL(page.url()).hash).toBe('');
  });

  test('Reset clears the URL hash and restores default traversal filters', async ({ page }) => {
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

    // Seed a hash so Reset proves it clears any pre-existing URL hash.
    await page.evaluate(() => {
      window.history.replaceState(
        null,
        '',
        `${window.location.pathname}${window.location.search}#entities=stale`,
      );
    });
    expect(new URL(page.url()).hash).toBe('#entities=stale');

    const directionGroup = page.locator('[role="group"][aria-label="Relationship direction"]');
    await directionGroup.locator('button', { hasText: /^Out$/ }).click();
    const hasMakerCheckbox = page
      .locator('fieldset.relation-filters label')
      .filter({ hasText: /^hasMaker$/ })
      .locator('input[type="checkbox"]');
    await hasMakerCheckbox.check();
    await expect(hasMakerCheckbox).toBeChecked();

    await page.locator('button[aria-label="Reset graph"]').click();
    await expect(page.locator('.graph-stats')).toContainText('0 nodes');
    expect(new URL(page.url()).hash).toBe('');

    // Re-select an entity so traversal controls mount again, then confirm defaults.
    await bancroftItem.click();
    await expect(page.locator('.graph-stats')).toContainText('3 nodes');
    await expect(directionGroup.locator('button', { hasText: /^Both$/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(hasMakerCheckbox).not.toBeChecked();
  });

  test('deep link with a mismatched profile shows a warning notice', async ({ page }) => {
    const hash = `#entities=${encodeURIComponent(BANCROFT_IRI)}&profile=other-profile`;
    await page.goto(`/${hash}`);
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');
    await expect(page.locator('.graph-stats')).toContainText('1 nodes');

    await expect(page.locator('.graph-notice')).toContainText(/profile mismatch/i);
  });

  test('auto-restore with a mismatched build_id shows a warning notice', async ({ page }) => {
    const now = '2026-12-07T00:00:00.000Z';
    const staleSession = {
      version: '1.0.0',
      profile_id: 'fkg-wine',
      build_id: 'stale-build-id-0000',
      created_at: now,
      updated_at: now,
      entities: {
        [BANCROFT_IRI]: {
          __typename: 'OntologyEntity',
          id: BANCROFT_IRI,
          label: 'Bancroft Chardonnay',
          description: null,
          kind: 'Wine',
        },
      },
      relationships: {},
      selected_id: BANCROFT_IRI,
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
      { key: STORAGE_KEY_ACTIVE, payload: JSON.stringify(staleSession) },
    );

    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');
    await expect(page.locator('.graph-stats')).toContainText('1 nodes');

    await expect(page.locator('.graph-notice')).toContainText(/build mismatch/i);
  });

  test('auto-restore compatibility warning suspends auto-save until a graph change', async ({
    page,
  }) => {
    const now = '2026-12-07T00:00:00.000Z';
    const staleSession = {
      version: '1.0.0',
      profile_id: 'fkg-wine',
      build_id: 'stale-build-id-0000',
      created_at: now,
      updated_at: now,
      entities: {
        [BANCROFT_IRI]: {
          __typename: 'OntologyEntity',
          id: BANCROFT_IRI,
          label: 'Bancroft Chardonnay',
          description: null,
          kind: 'Wine',
        },
      },
      relationships: {},
      selected_id: BANCROFT_IRI,
      camera: { zoom: 1, pan: { x: 0, y: 0 } },
      pinned_nodes: [],
      layout_name: 'breadthfirst',
      direction: 'BOTH',
      include_inferred: true,
    };

    await page.goto('/');
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');
    await page.evaluate(
      ({ key, payload }) => {
        window.localStorage.setItem(key, payload);
      },
      { key: STORAGE_KEY_ACTIVE, payload: JSON.stringify(staleSession) },
    );

    await page.reload();
    await expect(page.locator('.graph-stats')).toContainText('1 nodes');
    await expect(page.locator('.graph-notice')).toContainText(/build mismatch/i);

    // Wait longer than the 2-second auto-save debounce: stored build_id must stay untouched.
    await page.waitForTimeout(2500);
    const savedBeforeEdit = await page.evaluate((key) => {
      const raw = window.localStorage.getItem(key);
      return raw ? (JSON.parse(raw) as { build_id?: string | null }) : null;
    }, STORAGE_KEY_ACTIVE);
    expect(savedBeforeEdit?.build_id).toBe('stale-build-id-0000');

    // Reloading again still shows the warning because auto-save stayed suspended.
    await page.reload();
    await expect(page.locator('.graph-notice')).toContainText(/build mismatch/i);

    // Mutate the graph via search selection; auto-save must resume and save the active build.
    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Forman');
    const formanItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Forman Chardonnay$/ }) });
    await expect(formanItem).toBeVisible();
    await formanItem.click();
    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Forman Chardonnay',
    );

    await page.waitForTimeout(2500);
    const savedAfterEdit = await page.evaluate((key) => {
      const raw = window.localStorage.getItem(key);
      return raw
        ? (JSON.parse(raw) as { build_id?: string | null; entities?: Record<string, unknown> })
        : null;
    }, STORAGE_KEY_ACTIVE);
    expect(savedAfterEdit?.build_id).not.toBe('stale-build-id-0000');
    expect(Object.keys(savedAfterEdit?.entities ?? {})).toContain(FORMAN_IRI);
  });

  test('auto-save resumes after a graph change on a shared deep link', async ({ page }) => {
    const sharedHash = `#entities=${encodeURIComponent(BANCROFT_IRI)}`;
    await page.goto(`/${sharedHash}`);
    await expect(page.locator('.ontology-title')).toContainText('Wine Graph Explorer');
    await expect(page.locator('.graph-stats')).toContainText('1 nodes');

    // Wait longer than the debounce: auto-save remains suspended on initial load.
    await page.waitForTimeout(2500);
    const savedBeforeEdit = await page.evaluate((key) => window.localStorage.getItem(key), STORAGE_KEY_ACTIVE);
    expect(savedBeforeEdit).toBeNull();

    // Mutate the graph via search selection; auto-save must resume.
    const searchInput = page.locator('input[type="search"]');
    await searchInput.fill('Forman');
    const formanItem = page
      .locator('.entity-result-item')
      .filter({ has: page.locator('.entity-result-label', { hasText: /^Forman Chardonnay$/ }) });
    await expect(formanItem).toBeVisible();
    await formanItem.click();
    await expect(page.locator('.resource-header .resource-title')).toContainText(
      'Forman Chardonnay',
    );

    await page.waitForTimeout(2500);
    const savedAfterEdit = await page.evaluate((key) => {
      const raw = window.localStorage.getItem(key);
      return raw ? (JSON.parse(raw) as { entities?: Record<string, unknown> }) : null;
    }, STORAGE_KEY_ACTIVE);
    expect(Object.keys(savedAfterEdit?.entities ?? {})).toContain(FORMAN_IRI);
  });
});
