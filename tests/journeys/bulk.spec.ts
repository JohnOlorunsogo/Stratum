/** TSK-7: many tasks at once, on to another project, and back again. */
import type { Page } from "@playwright/test";
import {
  addTask,
  addToProject,
  choose,
  createProject,
  pick,
  row,
  take,
  together,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const titles = (page: Page) => page.locator(".tasks .title");
const bar = (page: Page) => page.getByRole("region", { name: "Chosen tasks" });
const dialog = (page: Page) => page.getByRole("dialog");
const act = (page: Page, name: string) => bar(page).getByRole("button", { name }).click();

const tick = (page: Page, title: string) => row(page, title).locator(".col-tick .check").click();

/** Chooses what to change. */
async function fields(page: Page, ...names: string[]): Promise<void> {
  await dialog(page)
    .getByRole("button", { name: /What to change/ })
    .click();
  for (const name of names) await take(page.getByRole("option", { name, exact: true }));
  await page.keyboard.press("Escape");
}

test("many tasks change, move and come back", async ({ browser }) => {
  test.slow();
  const { owner, member, org, project } = await together(browser);
  await addToProject(owner, "Member Person");
  for (const title of ["Sitemap", "Copy deck", "Banner", "Audit"]) await addTask(owner, title);
  await expect(titles(member)).toHaveText(["Sitemap", "Copy deck", "Banner", "Audit"]);

  // Opening a task and choosing it are different things
  await tick(owner, "Sitemap");
  await tick(owner, "Copy deck");
  await expect(bar(owner)).toContainText("2 tasks chosen");
  await expect(owner.getByRole("complementary").filter({ hasText: "History" })).toHaveCount(0);

  // Someone changes one of them while the other person is still deciding
  await act(owner, "Change");
  await fields(owner, "Status", "Due");
  await noProblems(owner, "changing many tasks");
  const other = await browser.newContext({ storageState: await owner.context().storageState() });
  const second = await other.newPage();
  await second.goto(project);
  await row(second, "Copy deck").click();
  await pick(second, /Status$/, "Done");
  await expect(row(owner, "Copy deck")).toContainText("Done");
  await dialog(owner)
    .getByRole("button", { name: /Status$/ })
    .click();
  await take(owner.getByRole("option", { name: "In progress" }));
  await dialog(owner).getByRole("textbox", { name: "Due" }).fill("2030-05-01");
  await dialog(owner).getByRole("button", { name: "Change 2 tasks" }).click();
  await expect(owner.getByText("1 task changed.")).toBeVisible();
  await expect(owner.locator(".skipped")).toContainText("Copy deck");
  await noProblems(owner, "tasks that stayed as they were");
  await expect(row(owner, "Sitemap")).toContainText("In progress");
  await expect(row(owner, "Copy deck")).toContainText("Done");
  await expect(row(member, "Sitemap")).toContainText("In progress");

  // And back
  await owner.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(owner.getByText("Undone for 1 task.")).toBeVisible();
  await expect(row(owner, "Sitemap")).toContainText("Backlog");
  await owner.getByRole("button", { name: "Dismiss" }).click();

  // Everything at once, deleted, and brought back from the list of recent changes
  await owner.getByRole("columnheader").first().locator(".check").click();
  await expect(bar(owner)).toContainText("4 tasks chosen");
  await act(owner, "Delete");
  await dialog(owner).getByRole("button", { name: "Delete 4 tasks" }).click();
  await expect(owner.getByText("4 tasks deleted.")).toBeVisible();
  await expect(titles(member)).toHaveCount(0);
  await owner.reload();
  await owner.getByRole("button", { name: "Undo a change to many tasks" }).click();
  await noProblems(owner, "recent changes");
  await dialog(owner)
    .getByRole("button", { name: /^Undo.*4 tasks deleted/ })
    .click();
  await expect(titles(owner)).toHaveText(["Sitemap", "Copy deck", "Banner", "Audit"]);
  await expect(titles(member)).toHaveText(["Sitemap", "Copy deck", "Banner", "Audit"]);

  // To another project, where the owner of a task may not be
  await row(owner, "Banner").click();
  await pick(owner, /Owner$/, "Member Person");
  await owner.getByRole("button", { name: "Close" }).click();
  await expect(row(owner, "Banner")).toContainText("Member Person");
  await createProject(owner, "Second project");
  await owner.goto(project);
  await tick(owner, "Banner");
  await act(owner, "Move");
  await choose(owner, "Project", await nameOf(owner, org, "Second project"));
  await expect(dialog(owner)).toContainText("Member Person is not on that project");
  await noProblems(owner, "moving tasks");
  await dialog(owner).getByRole("button", { name: "Move 1 task" }).click();
  await expect(owner.getByText("1 task moved to Second project.")).toBeVisible();
  await expect(titles(owner)).toHaveText(["Sitemap", "Copy deck", "Audit"]);
  await expect(titles(member)).toHaveText(["Sitemap", "Copy deck", "Audit"]);
  await owner.getByRole("link", { name: "Open Second project" }).click();
  await row(owner, "Banner").click();
  await owner.getByRole("tab", { name: "History" }).click();
  await expect(owner.getByRole("list", { name: "History" })).toContainText("Moved");
  await owner.goto(project);
  await owner.getByRole("button", { name: "Undo a change to many tasks" }).click();
  await dialog(owner)
    .getByRole("button", { name: /^Undo.*1 task moved/ })
    .click();
  await expect(titles(member)).toHaveText(["Sitemap", "Copy deck", "Banner", "Audit"]);
  await expect(row(owner, "Banner")).toContainText("Member Person");

  // A contributor may copy, but not move
  await tick(member, "Sitemap");
  await expect(bar(member).getByRole("button", { name: "Move" })).toHaveCount(0);
  await act(member, "Copy");
  await dialog(member).getByRole("button", { name: "Copy 1 task" }).click();
  await expect(member.getByText("1 task copied.")).toBeVisible();
  await expect(titles(owner)).toHaveText([
    "Sitemap",
    "Copy deck",
    "Banner",
    "Audit",
    "Copy of Sitemap",
  ]);
  await other.close();
});

test("many tasks by keyboard alone", async ({ browser }) => {
  const { owner } = await together(browser);
  for (const title of ["One", "Two", "Three"]) await addTask(owner, title);
  await row(owner, "One").focus();
  // Space ticks it, Enter would open it
  await owner.keyboard.press("Space");
  await owner.keyboard.press("ArrowDown");
  await owner.keyboard.press("Space");
  await expect(bar(owner)).toContainText("2 tasks chosen");
  await bar(owner).getByRole("button", { name: "Delete" }).press("Enter");
  await dialog(owner).getByRole("button", { name: "Delete 2 tasks" }).press("Enter");
  await expect(titles(owner)).toHaveText(["Three"]);
  await owner.getByRole("button", { name: "Undo", exact: true }).press("Enter");
  await expect(titles(owner)).toHaveText(["One", "Two", "Three"]);
});

/** As the list of projects has it: its code, then its name. */
async function nameOf(page: Page, org: string, name: string): Promise<string> {
  const found = await page.request.get(`/v1/orgs/${org}/projects`, { params: { q: name } });
  const project = (await found.json()).items[0];
  return `${project.code} ${project.name}`;
}
