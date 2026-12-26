import { test as setup } from "@playwright/test";
import { kept, PASSWORD, SEEDED, signIn, visitor } from "./people.ts";

// Once for all journeys: each code from an authenticator app works only once
for (const email of SEEDED) {
  setup(`${email} signs in with a password and a code`, async ({ browser }) => {
    setup.setTimeout(60_000);
    const page = await visitor(browser);
    await signIn(page, email, PASSWORD);
    await page.context().storageState({ path: kept(email) });
  });
}
