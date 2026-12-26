import { type Browser, test as setup } from "@playwright/test";
import { ADA, kept, open, PASSWORD, SEEDED, signIn, visitor } from "./people.ts";

// Once for all journeys: each code from an authenticator app works only once
for (const email of SEEDED) {
  setup(`${email} signs in with a password and a code`, async ({ browser }) => {
    setup.setTimeout(60_000);
    const page = await visitor(browser);
    await signIn(page, email, PASSWORD);
    await page.context().storageState({ path: kept(email) });
    if (email === ADA) await tidy(browser);
  });
}

/** Earlier runs left their tasks in the sample project. Only those: `unique` ends every title of
 * theirs in the same way. */
async function tidy(browser: Browser): Promise<void> {
  const page = await open(browser, ADA);
  const [, , org, , project] = new URL(page.url()).pathname.split("/");
  const found = await page.request.get(`/v1/orgs/${org}/tasks?project_id=${project}&limit=1000`);
  const old = ((await found.json()).items as { id: string; title: string }[]).filter((t) =>
    / [0-9a-f]{8}( renamed| by Ada| by Ben)?$/.test(t.title),
  );
  const headers = { origin: new URL(page.url()).origin };
  for (const t of old) await page.request.delete(`/v1/orgs/${org}/tasks/${t.id}`, { headers });
  await page.close();
}
