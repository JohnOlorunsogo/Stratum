/** VIW-3 and ORG-6: My Work, and handing someone's work over when they leave. */
import type { Page } from "@playwright/test";
import {
  address,
  addTask,
  addToProject,
  choose,
  createProject,
  finishWithPasskey,
  invite,
  passkeyDevice,
  pick,
  row,
  titleField,
  together,
  unique,
  visitor,
} from "./people.ts";
import { expect, test } from "./test.ts";

const work = (page: Page, group: string, title: string) =>
  page.getByRole("list", { name: group, exact: true }).getByRole("link").filter({ hasText: title });

test("My Work follows what others give, move and finish", async ({ browser }) => {
  const { owner: ada, member: ben } = await together(browser);
  await addToProject(ada, "Member Person");
  await ben.getByRole("link", { name: "My Work" }).click();
  await expect(ben.getByText("Live", { exact: true })).toBeVisible();
  const title = unique("For Ben");
  await addTask(ada, title);
  await row(ada, title).click();
  await expect(titleField(ada)).toBeVisible();

  await pick(ada, /Owner/, "Member Person");
  await expect(work(ben, "No date", title)).toBeVisible();
  await expect(work(ben, "No date", title)).toContainText("Watched project");

  await ada.getByLabel("Due").fill("2020-03-02");
  await ada.getByLabel("Due").press("Enter");
  await expect(work(ben, "Overdue", title)).toBeVisible();
  await expect(work(ben, "No date", title)).toHaveCount(0);

  // From the list to the task itself, and back
  await work(ben, "Overdue", title).click();
  await expect(titleField(ben)).toHaveValue(title);
  await pick(ben, /Status/, "In progress");
  await ben.getByRole("link", { name: "My Work" }).click();
  await expect(work(ben, "Overdue", title)).toContainText("In progress");

  // Two who change one field at once are asked which it should be. Here the second has seen the first
  await expect(ada.getByRole("button", { name: /Status/ })).toContainText("In progress");
  await pick(ada, /Status/, "Done");
  await expect(ben.getByText(title)).toHaveCount(0);
});

test("whoever takes over gets the work, but nothing private opens to them", async ({ browser }) => {
  test.setTimeout(90_000);
  const { owner, member, project } = await together(browser);
  const heir = await visitor(browser);
  await passkeyDevice(heir);
  await heir.goto(await invite(owner, address("heir")));
  await finishWithPasskey(heir, "Heir Person");
  await expect(heir.getByRole("heading", { name: "No projects yet" })).toBeVisible();

  await createProject(owner, "Secret project");
  const secret = owner.url();
  for (const [url, title] of [
    [project, "Open work"],
    [secret, "Secret work"],
  ] as const) {
    await owner.goto(url);
    await addToProject(owner, "Member Person");
    await addTask(owner, title);
    await row(owner, title).click();
    await pick(owner, /Owner/, "Member Person");
    await owner.getByRole("button", { name: "Close" }).click();
  }
  await member.getByRole("link", { name: "My Work" }).click();
  await expect(work(member, "No date", "Secret work")).toBeVisible();

  await owner.getByRole("link", { name: "People" }).click();
  await owner.getByRole("button", { name: "Manage Member Person" }).click();
  await owner.getByRole("button", { name: "Remove from organization" }).click();
  await expect(owner.getByText("2 open tasks")).toBeVisible();
  await choose(owner, "Who takes over", "Heir Person");
  await owner.getByRole("button", { name: "Remove from organization" }).click();
  await expect(owner.getByRole("dialog")).toHaveCount(0);

  await expect(work(heir, "No date", "Open work")).toBeVisible();
  await expect(heir.getByText("Secret work")).toHaveCount(0);
  await expect(member.getByRole("heading", { name: "Nothing here" })).toBeVisible();
  await expect(member.getByText("Secret work")).toHaveCount(0);
  await owner.getByRole("link", { name: "My Work" }).click();
  await expect(work(owner, "Needs an owner", "Secret work")).toBeVisible();
  await heir.goto(secret);
  await expect(heir.getByRole("heading", { name: "Nothing here" })).toBeVisible();
});
