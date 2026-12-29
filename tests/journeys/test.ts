import { test as base } from "@playwright/test";

export { expect } from "@playwright/test";

/** Closes what a test opened. The browser is shared by all tests of a worker, and a page left open
 * goes on asking the server for news: after some 50 tests they brought the hosted machine to a
 * standstill, and whichever test ran then failed. */
export const test = base.extend<{ leavesNothingOpen: undefined }>({
  leavesNothingOpen: [
    async ({ browser }, use) => {
      await use(undefined);
      await Promise.all(browser.contexts().map((context) => context.close()));
    },
    { auto: true },
  ],
});
