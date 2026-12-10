import { expect, test as base } from '@playwright/test';

// Use this fixture only for preview API setup across the Kubernetes port-forward.
// Browser requests continue to use the standard Playwright page fixture.
export const test = base.extend({
  request: async ({ baseURL, playwright, ignoreHTTPSErrors, userAgent }, use) => {
    const client = await playwright.request.newContext({
      baseURL,
      ignoreHTTPSErrors,
      userAgent,
      extraHTTPHeaders: { Connection: 'close' },
    });
    try {
      await use(client);
    } finally {
      await client.dispose();
    }
  },
});

export { expect };
