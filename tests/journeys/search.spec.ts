/** SRC-1 and DSH-2: finding things by their words, and the personal page. */
import type { Page } from "@playwright/test";
import { ADA, addTask, BEN, CLEO, createProject, open, row, titleField, unique } from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const box = (page: Page) => page.getByRole("searchbox", { name: /^Search/ });
const found = (page: Page, what: string) => page.getByRole("region", { name: what, exact: true });

test("a private task is found by its words and number, and only by who can open it", async ({
  browser,
}) => {
  const word = `Zq${crypto.randomUUID().slice(0, 6)}`;
  const ada = await open(browser, ADA);
  await createProject(ada, unique("Quiet"));
  await addTask(ada, `Crème ${word} poster`);
  await row(ada, `Crème ${word} poster`).click();
  await expect(titleField(ada)).toBeVisible();
  await ada.getByRole("tab", { name: "Comments" }).click();
  await ada.getByRole("button", { name: "Write a comment" }).click();
  await ada.getByRole("textbox", { name: "New comment" }).click();
  await ada.keyboard.type(`Print the ${word} one twice`);
  await ada.getByRole("button", { name: "Comment to the team" }).click();
  await expect(ada.getByText(`Print the ${word} one twice`)).toBeVisible();
  await ada.getByRole("button", { name: "Close", exact: true }).click();
  await expect(titleField(ada)).toBeHidden();
  const code = await row(ada, `Crème ${word} poster`).locator(".code").innerText();

  // By keyboard alone
  await ada.keyboard.press("ControlOrMeta+k");
  await expect(box(ada)).toBeFocused();
  // Without the accent, and unfinished
  await ada.keyboard.type(`creme ${word.slice(0, -1).toLowerCase()}`);
  await expect(found(ada, "Tasks").getByRole("listitem")).toHaveCount(1);
  await expect(found(ada, "Tasks").locator("mark")).toHaveText(["Crème", word]);
  await noProblems(ada, "search");
  await box(ada).fill(word);
  await expect(found(ada, "Comments")).toContainText(`Print the ${word} one twice`);
  await ada.setViewportSize({ width: 375, height: 812 });
  await noProblems(ada, "search on a phone");
  expect(await ada.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(375);
  await found(ada, "Tasks").getByRole("link").click();
  await expect(titleField(ada)).toHaveValue(`Crème ${word} poster`);
  expect(code).toMatch(/-1$/);

  for (const who of [BEN, CLEO]) {
    const page = await open(browser, who, { colorScheme: "dark" });
    await page.getByRole("link", { name: /^Search/ }).click();
    for (const typed of [word, code]) {
      await box(page).fill(typed);
      await expect(page.getByText(`Nothing with “${typed}” that you can open.`)).toBeVisible();
    }
    await noProblems(page, "search without results");
  }
});

test("the personal page: work, hours and what happened", async ({ browser }) => {
  const page = await open(browser, ADA);
  const title = unique("Fresh");
  await createProject(page, unique("Busy"));
  await addTask(page, title);
  await page.getByRole("link", { name: "My Work" }).click();
  await expect(page.getByRole("heading", { name: "My Work" })).toBeVisible();
  const week = page.getByRole("complementary", { name: "Your week" });
  await expect(week.getByRole("list", { name: "Hours by day" })).toBeVisible();
  await expect(async () => {
    await page.reload();
    const all = week.getByRole("list", { name: "Activity" });
    await expect(all).toContainText(title, { timeout: 1_500 });
  }).toPass({ timeout: 15_000 });
  await noProblems(page, "my work");
  await week.getByRole("link", { name: "Go to my time" }).click();
  await expect(page.getByRole("heading", { name: "My time" })).toBeVisible();
});
