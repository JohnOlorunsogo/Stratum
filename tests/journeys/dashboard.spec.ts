/** The dashboards of owners and administrators, and what the one lets the other see. */
import type { Browser, Page } from "@playwright/test";
import {
  address,
  createOrganization,
  createProject,
  finishWithPasskey,
  letter,
  passkeyDevice,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const part = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

async function ownerAndAdministrator(browser: Browser) {
  const [owner, admin] = [await visitor(browser), await visitor(browser)];
  await signUp(owner, address("owner"), "Owner Person");
  const org = await createOrganization(owner, unique("Lookout"));
  await createProject(owner, "Lighthouse", true);
  const email = address("admin");
  const r = await owner.request.post(`/v1/orgs/${org}/invitations`, {
    data: { email, role: "administrator" },
    headers: { origin: new URL(owner.url()).origin },
  });
  expect(r.ok(), await r.text()).toBe(true);
  await passkeyDevice(admin);
  await admin.goto(await letter(email, "invited you"));
  await finishWithPasskey(admin, "Admin Person");
  await expect(admin.getByRole("heading", { name: "My Work" })).toBeVisible();
  return { owner, admin, org };
}

test("an owner chooses what administrators see", async ({ browser }) => {
  test.setTimeout(90_000);
  const { owner, admin, org } = await ownerAndAdministrator(browser);
  await admin.getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(part(admin, "To see to")).toBeVisible();
  await expect(part(admin, "Projects").getByRole("link", { name: "Lighthouse" })).toBeVisible();
  await expect(part(admin, "Waiting for clients")).toHaveCount(0);
  await expect(admin.getByRole("columnheader", { name: "Budget used" })).toHaveCount(0);
  await expect(admin.getByRole("button", { name: "What administrators see" })).toHaveCount(0);

  await owner.goto(`/o/${org}/dashboard`);
  await expect(owner.getByRole("heading", { name: "0 of 1 project needs a look" })).toBeVisible();
  await expect(part(owner, "Your plan")).toBeVisible();
  await owner.getByRole("button", { name: "What administrators see" }).click();
  const panel = owner.getByRole("dialog", { name: "What administrators see" });
  const waiting = panel.getByRole("switch", { name: "Waiting for clients" });
  await expect(waiting).not.toBeChecked();
  // One right after the other: each has to come through
  await waiting.focus();
  await owner.keyboard.press("Space");
  await panel.getByRole("switch", { name: "Who is here this week" }).focus();
  await owner.keyboard.press("Space");
  await panel.getByRole("radio", { name: "Percent only" }).click();
  await expect(waiting).toBeChecked();
  await expect(panel.getByRole("radio", { name: "Percent only" })).toBeChecked();
  await noProblems(owner, "what administrators see");

  await panel.getByRole("button", { name: "See their dashboard" }).click();
  await expect(owner.getByText("This is what administrators see")).toBeVisible();
  await expect(part(owner, "Waiting for clients")).toBeVisible();
  await expect(part(owner, "Who is here this week")).toHaveCount(0);
  await owner.getByRole("button", { name: "Back to your dashboard" }).click();
  await expect(part(owner, "Your plan")).toBeVisible();

  await admin.reload();
  await expect(part(admin, "Waiting for clients")).toBeVisible();
  await expect(part(admin, "Who is here this week")).toHaveCount(0);
  await expect(admin.getByRole("columnheader", { name: "Budget used" })).toBeVisible();

  await owner.goto(`/o/${org}/audit`);
  const row = owner.getByRole("row", {
    name: /What administrators see changed waiting for clients: on/,
  });
  await expect(row).toBeVisible();
});

test("two owners change it at the same moment", async ({ browser }) => {
  const page = await visitor(browser);
  await signUp(page, address("owner"), "Owner Person");
  const org = await createOrganization(page, unique("Lookout"));
  await page.goto(`/o/${org}/dashboard`);
  await expect(page.getByRole("heading", { name: "No project is under way" })).toBeVisible();
  await page.getByRole("button", { name: "What administrators see" }).click();
  const hours = page.getByRole("switch", { name: "Hours by team" });
  await expect(hours).not.toBeChecked();
  // The other one, in between
  const r = await page.request.patch(`/v1/orgs/${org}/dashboard/sharing`, {
    data: { projects: false },
    headers: { "if-match": '"0"', origin: new URL(page.url()).origin },
  });
  expect(r.ok(), await r.text()).toBe(true);
  await hours.focus();
  await page.keyboard.press("Space");
  await expect(page.getByText("Another owner changed this at the same moment")).toBeVisible();
  await expect(hours).not.toBeChecked();
  await expect(page.getByRole("switch", { name: "Projects" })).not.toBeChecked();
  // And from there it goes on
  await page.keyboard.press("Space");
  await expect(hours).toBeChecked();
  await expect(page.getByText("Another owner changed this at the same moment")).toHaveCount(0);
});

test("a member has no dashboard", async ({ browser }) => {
  const [owner, member] = [await visitor(browser), await visitor(browser)];
  await signUp(owner, address("owner"), "Owner Person");
  const org = await createOrganization(owner, unique("Lookout"));
  const email = address("member");
  await owner.request.post(`/v1/orgs/${org}/invitations`, {
    data: { email, role: "member" },
    headers: { origin: new URL(owner.url()).origin },
  });
  await passkeyDevice(member);
  await member.goto(await letter(email, "invited you"));
  await finishWithPasskey(member, "Member Person");
  await expect(member.getByRole("heading", { name: "My Work" })).toBeVisible();
  await expect(member.getByRole("link", { name: "Dashboard", exact: true })).toHaveCount(0);
  await member.goto(`/o/${org}/dashboard`);
  await expect(member.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(member.getByRole("region", { name: "To see to" })).toHaveCount(0);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`it can be read by everyone, in the ${colorScheme} theme`, async ({ browser }) => {
    const page = await visitor(browser, { colorScheme, viewport: { width: 1700, height: 1200 } });
    await signUp(page, address("owner"), "Owner Person");
    const org = await createOrganization(page, unique("Lookout"));
    await createProject(page, "Lighthouse", true);
    await page.getByLabel("New task title").fill("Paint the door");
    await page.getByRole("button", { name: "Add task" }).click();
    await page.goto(`/o/${org}/dashboard`);
    const weeks = part(page, "Tasks finished and added");
    // Each bar says what it stands for, without a pointer too
    const now = weeks.getByRole("img", { name: /, 0 finished, [1-9]\d* added$/ }).last();
    await now.focus();
    await expect(page.getByRole("tooltip")).toContainText("0 finished");
    await noProblems(page, "with a tip open");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("tooltip")).toHaveCount(0);
    await noProblems(page, "an owner's");
    await weeks.getByRole("button", { name: "Table of tasks finished and added" }).click();
    await expect(weeks.getByRole("row")).toHaveCount(13);
    await noProblems(page, "as a table");
    await page.goto(`/o/${org}/dashboard?see=administrators`);
    await expect(part(page, "How people sign in")).toBeVisible();
    await noProblems(page, "an administrator's");
    await page.setViewportSize({ width: 375, height: 812 });
    await noProblems(page, "on a phone");
  });
}
