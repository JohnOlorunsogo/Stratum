/** Ending a session or a membership must cut off the API and open screens within 60 seconds. */
import { type Browser, expect, type Page, test } from "@playwright/test";
import { sql } from "./database.ts";
import {
  address,
  addTask,
  createOrganization,
  createProject,
  finishWithPasskey,
  invite,
  passkeyDevice,
  row,
  signUp,
  unique,
  visitor,
} from "./people.ts";

const LIMIT = 60_000;

async function together(browser: Browser) {
  const [owner, member] = [await visitor(browser), await visitor(browser)];
  await signUp(owner, address("owner"), "Owner Person");
  const org = await createOrganization(owner, unique("Gate"));
  await createProject(owner, "Watched project", true);
  const project = owner.url();
  const email = address("member");
  await passkeyDevice(member);
  await member.goto(await invite(owner, email));
  await finishWithPasskey(member, "Member Person");
  await expect(member.getByText("Live", { exact: true })).toBeVisible();
  await owner.goto(project);
  await expect(owner.getByText("Live", { exact: true })).toBeVisible();
  return { owner, member, org, email };
}

/** Asks as the open page would, with the cookies it still holds. */
const api = (page: Page, org: string) =>
  page.request.get(`/v1/orgs/${org}/projects`).then((r) => r.status());

async function cutOff(member: Page, start: number, gone: RegExp) {
  await expect(member.getByRole("heading", { name: gone })).toBeVisible({ timeout: LIMIT });
  const took = performance.now() - start;
  expect(took).toBeLessThan(LIMIT);
  return `${(took / 1000).toFixed(1)} s`;
}

test("a session ended from another device closes at once", async ({ browser }) => {
  const { owner, member, org } = await together(browser);
  const other = await visitor(browser, { storageState: await member.context().storageState() });
  // The same session, so end it by its own name as the account page of a second device would
  const sessions = await (await other.request.get("/v1/me/sessions")).json();
  const start = performance.now();
  await other.request.delete(`/v1/me/sessions/${sessions[0].id}`);
  expect(await api(member, org)).toBe(401);
  console.log(`session ended, announced: ${await cutOff(member, start, /^Sign in$/)}`);
  await addTask(owner, "After the end");
  await expect(row(member, "After the end")).toHaveCount(0);
});

test("a removed member loses the API and the open screen", async ({ browser }) => {
  const { owner, member, org } = await together(browser);
  await owner.getByRole("link", { name: "People" }).click();
  await owner.getByRole("button", { name: "Manage Member Person" }).click();
  await owner.getByRole("button", { name: "Remove from organization" }).click();
  const start = performance.now();
  await owner.getByRole("button", { name: "Remove from organization" }).click();
  await expect(owner.getByRole("dialog")).toHaveCount(0);
  expect(await api(member, org)).toBe(404);
  console.log(`member removed, announced: ${await cutOff(member, start, /Nothing here/)}`);
});

// Written straight into the database, so no event is ever sent. Only the regular recheck is left.
test("without any announcement, an ended session still closes in time", async ({ browser }) => {
  test.setTimeout(120_000);
  const { member, org, email } = await together(browser);
  const start = performance.now();
  sql(`UPDATE identity.session SET ended_at = now(), end_reason = 'ended_by_user' WHERE user_id =
    (SELECT id FROM identity.user_account WHERE email = '${email}')`);
  expect(await api(member, org)).toBe(401);
  console.log(`session ended, not announced: ${await cutOff(member, start, /^Sign in$/)}`);
});

test("without any announcement, an ended membership still closes in time", async ({ browser }) => {
  test.setTimeout(120_000);
  const { member, org, email } = await together(browser);
  const start = performance.now();
  sql(`UPDATE identity.membership SET ended_at = now() WHERE org_id = '${org}' AND user_id =
    (SELECT id FROM identity.user_account WHERE email = '${email}')`);
  expect(await api(member, org)).toBe(404);
  console.log(`member removed, not announced: ${await cutOff(member, start, /Nothing here/)}`);
});

test("an old refresh token ends every session that came from it", async ({ browser }) => {
  test.setTimeout(60_000);
  const page = await visitor(browser);
  await signUp(page, address("copied"), "Copied Person");
  const refresh = async () =>
    (await page.context().cookies("http://localhost:55173/v1/auth/refresh")).find(
      (c) => c.name === "refresh",
    )?.value as string;
  const stolen = await refresh();
  expect((await page.request.post("/v1/auth/refresh")).status()).toBe(204);
  expect(await refresh()).not.toBe(stolen);
  // Two tabs may use the same token in the same moment. Wait until that is over.
  await page.waitForTimeout(10_500);
  const thief = await visitor(browser);
  const reused = await thief.request.post("/v1/auth/refresh", {
    headers: { cookie: `refresh=${stolen}` },
  });
  expect(reused.status()).toBe(401);
  // The rightful holder is out too: nobody can tell the two apart
  expect((await page.request.get("/v1/me")).status()).toBe(401);
  expect((await page.request.post("/v1/auth/refresh")).status()).toBe(401);
});
