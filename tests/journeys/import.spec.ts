/** INT-1: tasks from a spreadsheet, with its mistakes shown first. */
import type { Page } from "@playwright/test";
import {
  address,
  choose,
  createOrganization,
  createProject,
  pick,
  row,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const titles = (page: Page) => page.locator(".tasks .title");
const go = (page: Page, count: string) => page.getByRole("button", { name: `Import ${count}` });

async function give(page: Page, name: string, ...lines: string[]): Promise<void> {
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /^Choose (a CSV|another) file$/ }).click();
  await (await chooser).setFiles({
    name,
    mimeType: "text/csv",
    buffer: Buffer.from(lines.join("\r\n")),
  });
}

test("a spreadsheet becomes tasks once its mistakes are put right", async ({ browser }) => {
  const page = await visitor(browser);
  const email = address("importer");
  await signUp(page, email, "Importing Person");
  await createOrganization(page, unique("Import"));
  await createProject(page, "Harbor website");
  const project = page.url();
  await page.getByRole("link", { name: "import them from a spreadsheet" }).click();
  await noProblems(page, "import, no file yet");
  await give(
    page,
    "plan.csv",
    "Item,Who,Status,Deadline,Part of",
    `Sitemap,${email},Blocked,31/05/2030,`,
    "Header,nobody@else.test,Done,04/05/2030,Sitemap",
    "Footer,,,soon,Sitemap",
  );
  // What a column is cannot always be guessed
  await expect(page.getByText("Say which column holds the titles")).toBeVisible();
  await expect(go(page, "0 tasks")).toBeDisabled();
  // Answers count at once, also while the check of the one before is still on its way
  const replies = Promise.withResolvers<void>();
  await page.route("**/imports/check", async (route) => {
    await replies.promise;
    await route.continue();
  });
  await pick(page, /Item$/, "Title");
  await pick(page, /Who$/, "Owner, by email");
  replies.resolve();
  const troubles = page.getByRole("table", { name: "To put right" });
  await expect(troubles).toContainText("Say which status “Blocked” stands for");
  await expect(troubles.getByRole("row", { name: /^3 Who nobody@else.test/ })).toBeVisible();
  await expect(
    troubles.getByRole("row", { name: /^4 Deadline “soon” is not a date/ }),
  ).toBeVisible();
  await noProblems(page, "import with problems");
  await page.setViewportSize({ width: 390, height: 800 });
  await noProblems(page, "import with problems on a phone");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    ),
  ).toBe(0);
  await page.setViewportSize({ width: 1280, height: 800 });
  await pick(page, /Blocked \(1\)$/, "In progress");
  await page.getByText("Import without the person").click();
  await expect(troubles.getByRole("row")).toHaveCount(2);
  await expect(go(page, "3 tasks")).toBeDisabled();

  // The last one is in the file itself. The answers so far belong to the old file
  await give(
    page,
    "plan-2.csv",
    "Title,Owner,Status,Due,Parent",
    `Sitemap,${email},In progress,31/05/2030,`,
    "Header,,Done,04/05/2030,Sitemap",
    "Footer,,,,Sitemap",
  );
  await expect(page.getByRole("table", { name: "First tasks" })).toContainText("Part of Sitemap");
  await expect(troubles).toHaveCount(0);
  await noProblems(page, "import, ready");
  await go(page, "3 tasks").click();
  await expect(page.getByText("3 tasks imported.")).toBeVisible();
  await page.getByRole("link", { name: "Harbor website", exact: true }).first().click();
  await expect(page).toHaveURL(project);
  await expect(titles(page)).toHaveText(["Sitemap", "Header", "Footer"]);
  await expect(row(page, "Sitemap")).toContainText("In progress");
});

test("a file with projects makes the ones that are missing", async ({ browser }) => {
  const page = await visitor(browser);
  await signUp(page, address("importer"), "Importing Person");
  await createOrganization(page, unique("Import"));
  await createProject(page, "Harbor website");
  await page.getByRole("link", { name: "All projects" }).click();
  await page.getByRole("link", { name: "Import tasks from a spreadsheet" }).click();
  await give(
    page,
    "all.csv",
    "Project,Title",
    "harbor WEBSITE,One",
    "Spring campaign,Two",
    ",Three",
  );
  await expect(page.getByText("No project is named here")).toBeVisible();
  const { items } = await (
    await page.request.get(`/v1/orgs/${new URL(page.url()).pathname.split("/")[2]}/projects`)
  ).json();
  await choose(page, "Project for tasks that name none", `${items[0].code} Harbor website`);
  const get = page.getByRole("region", { name: "What you get" });
  await expect(get).toContainText("Harbor website: 2 tasks");
  await expect(get).toContainText("Spring campaign (new): 1 task");
  await go(page, "3 tasks").click();
  await page.getByRole("link", { name: "Spring campaign", exact: true }).first().click();
  await expect(titles(page)).toHaveText(["Two"]);
});
