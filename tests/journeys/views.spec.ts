/** VIW-2: finding tasks, and keeping a way to look at them. */
import type { Page } from "@playwright/test";
import { addTask, addToProject, pick, row, take, together } from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const titles = (page: Page) => page.locator(".tasks .title");
const views = (page: Page) => page.getByRole("button", { name: /View$/ });
const filter = (page: Page) => page.getByRole("button", { name: /^Filter and sort/ });

/** From a list that stays open while choosing. */
async function some(page: Page, field: RegExp, ...options: string[]): Promise<void> {
  await page.getByRole("button", { name: field }).click();
  for (const option of options) await take(page.getByRole("option", { name: option }));
  await page.keyboard.press("Escape");
}

test("a filter becomes a view that the whole project shares", async ({ browser }) => {
  test.slow();
  const { owner, member } = await together(browser);
  await addToProject(owner, "Member Person");
  for (const title of ["Sitemap", "Copy deck", "Banner"]) await addTask(owner, title);
  await expect(member.getByLabel("New task title")).toBeVisible();
  await addTask(member, "Audit");
  const all = ["Sitemap", "Copy deck", "Banner", "Audit"];
  await expect(titles(owner)).toHaveText(all);

  // By words, and the address keeps it
  const find = owner.getByRole("searchbox", { name: "Find in these tasks" });
  await find.fill("copy");
  await expect(titles(owner)).toHaveText(["Copy deck"]);
  await expect(owner.getByText("1 of 4 tasks")).toBeVisible();
  await owner.reload();
  await expect(titles(owner)).toHaveText(["Copy deck"]);
  await expect(find).toHaveValue("copy");
  await find.fill("nothing like it");
  await expect(owner.getByRole("heading", { name: "No task matches" })).toBeVisible();
  await owner.getByRole("button", { name: "Clear the filter" }).click();
  await expect(titles(owner)).toHaveText(all);
  await expect(find).toHaveValue("");

  // By owner, in another order
  await filter(owner).click();
  await some(owner, /Owner$/, "Whoever is looking");
  await expect(titles(owner)).toHaveText(["Sitemap", "Copy deck", "Banner"]);
  await owner.getByRole("columnheader", { name: "Task" }).click();
  await expect(titles(owner)).toHaveText(["Banner", "Copy deck", "Sitemap"]);
  await owner.getByRole("columnheader", { name: "Task" }).click();
  await expect(titles(owner)).toHaveText(["Sitemap", "Copy deck", "Banner"]);
  await some(owner, /Columns$/, "Priority");
  await expect(owner.getByRole("columnheader", { name: "Priority" })).toBeVisible();

  // Shared, it shows each person their own tasks
  await owner.getByRole("button", { name: "Save as a view" }).click();
  await owner.getByRole("textbox", { name: "Name" }).fill("My own");
  await owner.getByText("Everyone on the project sees it").click();
  await owner.getByRole("button", { name: "Save", exact: true }).click();
  await expect(views(owner)).toContainText("My own");
  await views(member).click();
  await take(member.getByRole("option", { name: "My own" }));
  await expect(titles(member)).toHaveText(["Audit"]);
  await expect(member.getByRole("button", { name: "Delete view" })).toHaveCount(0);

  // A task that the filter hides is not lost without a word
  await owner.getByLabel("New task title").fill("Zebra");
  await owner.getByRole("button", { name: "Add task" }).click();
  await expect(titles(owner)).toHaveText(["Zebra", "Sitemap", "Copy deck", "Banner"]);
  await some(owner, /Priority$/, "Critical");
  await expect(owner.getByRole("heading", { name: "No task matches" })).toBeVisible();
  await owner.getByLabel("New task title").fill("Hidden one");
  await owner.getByRole("button", { name: "Add task" }).click();
  await expect(owner.getByText(/is added, but the filter hides it/)).toBeVisible();

  // The list follows the work of others
  await views(owner).click();
  await take(owner.getByRole("option", { name: "All tasks" }));
  await expect(titles(owner)).toHaveCount(6);
  await owner.getByRole("button", { name: /In groups by$/ }).click();
  await take(owner.getByRole("option", { name: "Status", exact: true }));
  const groups = owner.locator(".group-row strong");
  await expect(groups).toHaveText(["Backlog"]);
  await row(member, "Audit").click();
  await pick(member, /^(?!.*Filter).*Status$/, "Done");
  await expect(groups).toHaveText(["Backlog", "Done"]);

  // The same filter on the board
  await owner.getByRole("searchbox").fill("audit");
  await expect(titles(owner)).toHaveText(["Audit"]);
  await owner.getByRole("link", { name: "Board", exact: true }).click();
  await expect(owner.locator(".card-face")).toHaveCount(1);

  for (const scheme of ["light", "dark"] as const) {
    await owner.emulateMedia({ colorScheme: scheme });
    await noProblems(owner, `filtered board, ${scheme}`);
  }
});
