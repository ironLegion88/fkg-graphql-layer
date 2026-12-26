import type { Page } from '@playwright/test';
import { mockGraphQLResponse } from '../../src/testing/mockGraphQL';

export { mockEntities, mockProfile } from '../../src/testing/mockGraphQL';

let currentMockPathStatus = 'SUCCESS';
export function setMockPathStatus(status: string) {
  currentMockPathStatus = status;
}

export async function setupMockGraphQL(page: Page, overrides: Record<string, unknown> = {}) {
  await page.route('**/graphql', async (route) => {
    const postData = route.request().postDataJSON();
    const query = postData?.query || '';
    const variables = postData?.variables || {};

    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(mockGraphQLResponse(query, variables, overrides, currentMockPathStatus)),
    });
  });
}
