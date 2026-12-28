/** The documentation, and the tips that explain a control where it stands. */
import { expect, test } from "@playwright/test";
import { ADA, open, visitor } from "./people.ts";
import { noProblems } from "./rules.ts";

test("anyone can read and search the documentation", async ({ browser }) => {
  const page = await visitor(browser);
  await page.goto("/docs");
  await expect(page.getByRole("heading", { name: "How Stratum works", level: 1 })).toBeVisible();
  await noProblems(page, "the front of the documentation");

  await page.getByRole("searchbox", { name: "Search the documentation" }).fill("recovery codes");
  const found = page.getByRole("navigation", { name: "Found in the documentation" });
  await expect(found.getByRole("link").first()).toBeVisible();
  await noProblems(page, "what was found in the documentation");
  await page.getByRole("searchbox").fill("cannot sign in");
  await found.getByRole("link", { name: /I cannot sign in/ }).click();
  await expect(page).toHaveURL(/\/docs\/troubleshooting#cannot-sign-in$/);
  await expect(page.getByRole("heading", { name: "I cannot sign in" })).toBeInViewport();
  await noProblems(page, "a page of the documentation");

  // On to another page: it begins at its top, and its title has the focus
  await page
    .getByRole("navigation", { name: "Documentation" })
    .getByRole("link", { name: "Tasks", exact: true })
    .click();
  const title = page.getByRole("heading", { name: "Tasks", level: 1 });
  await expect(title).toBeFocused();
  await expect(title).toBeInViewport();

  await page.goto("/docs/nothing-like-this");
  await expect(page.getByRole("heading", { name: "No such page" })).toBeVisible();
});

test("a tip says more, by pointer and by keyboard, and leads to the right page", async ({
  browser,
}) => {
  const page = await open(browser, ADA);
  const tip = page.getByRole("tooltip");
  // A hand moves the pointer before it rests somewhere
  await page.mouse.move(600, 400);
  await page.getByRole("link", { name: "Approvals" }).hover();
  await expect(tip).toHaveText("Weeks of others that wait for your decision");
  await noProblems(page, "a screen with a tip");
  await page.keyboard.press("Escape");
  await expect(tip).toBeHidden();

  const search = page.getByRole("link", { name: /^Search/ });
  await page.getByRole("link", { name: "My Work" }).focus();
  await page.keyboard.press("Tab");
  await expect(search).toBeFocused();
  await expect(search).toHaveAccessibleDescription(
    "Finds projects, tasks and comments you may open",
  );

  await page.getByRole("link", { name: "My time" }).click();
  await expect(page.getByRole("heading", { name: "My time", level: 1 })).toBeVisible();
  const [guide] = await Promise.all([
    page.waitForEvent("popup"),
    page.getByRole("link", { name: "Documentation" }).click(),
  ]);
  await expect(guide).toHaveURL(/\/docs\/time$/);
});
