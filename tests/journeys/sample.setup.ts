import { existsSync } from "node:fs";
import type { Browser } from "@playwright/test";
import { letIntoAi } from "./ai.ts";
import { ADA, kept, open, PASSWORD, SEEDED, signIn, visitor } from "./people.ts";
import { expect, test as setup } from "./test.ts";

// Once for all journeys: each code from an authenticator app works only once
for (const email of SEEDED) {
  setup(`${email} signs in with a password and a code`, async ({ browser }) => {
    setup.setTimeout(60_000);
    // A person gets 60 codes a day, so the session of the last run is used while it lasts
    const page = existsSync(kept(email))
      ? await visitor(browser, { storageState: kept(email) })
      : await visitor(browser);
    // It is good for 10 minutes. One from the last run would end in the middle of this one
    const { origin } = new URL(setup.info().project.use.baseURL ?? "");
    await page.request.post("/v1/auth/refresh", { headers: { origin } });
    await page.goto("/organizations");
    const inside = page.getByRole("heading", { name: "Your organizations" });
    await expect(inside.or(page.getByRole("heading", { name: "Sign in" }))).toBeVisible();
    if (!(await inside.isVisible())) await signIn(page, email, PASSWORD);
    await page.context().storageState({ path: kept(email) });
    // Piled-up notices from earlier runs make the unread count check hundreds of old projects
    const me = (await (await page.request.get("/v1/me")).json()) as {
      organizations?: { id: string }[];
    };
    const until = new Date(Date.now() + 60_000).toISOString();
    for (const org of me.organizations ?? []) {
      await page.request.post(`/v1/orgs/${org.id}/notifications/read`, {
        headers: { origin },
        data: { until },
      });
    }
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
  // For its page among the screens. It stays off there
  letIntoAi(org as string);
  const headers = { origin: new URL(page.url()).origin };
  for (const t of old) await page.request.delete(`/v1/orgs/${org}/tasks/${t.id}`, { headers });
  await page.close();
}
