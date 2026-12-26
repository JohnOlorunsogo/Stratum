import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { ADA, addTask, open, row, titleField, unique } from "./people.ts";

async function noProblems(page: Page, where: string) {
  // Let entrance motion finish: half-faded text would fail the contrast rule
  await page.waitForFunction(() =>
    document.getAnimations().every((a) => a.playState !== "running"),
  );
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const found = violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`);
  expect(found, where).toEqual([]);
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`every screen passes the accessibility rules, ${colorScheme}`, async ({ browser }) => {
    const page = await open(browser, ADA, { colorScheme });
    const title = unique("Checked");
    await addTask(page, title);
    await noProblems(page, "task list");
    await row(page, title).click();
    await expect(titleField(page)).toBeVisible();
    await noProblems(page, "task panel");
    await page.getByRole("button", { name: /Status/ }).click();
    await expect(page.getByRole("option", { name: "Done" })).toBeVisible();
    await noProblems(page, "status menu");
    await page.keyboard.press("Escape");
    await page.goto("/sign-in");
    await page.getByLabel("Email").fill("nobody@example.test");
    await page.getByLabel("Password").fill("wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toContainText("not right");
    await noProblems(page, "sign in with an error");
    await page.goto("/o/00000000-0000-7000-8000-000000000000");
    await expect(page.getByRole("heading", { name: "Nothing here" })).toBeVisible();
    await noProblems(page, "nothing here");
  });
}

test("the whole slice works with only a keyboard", async ({ browser }) => {
  const page = await open(browser, ADA);
  const title = unique("Keyboard");
  await page.getByLabel("New task title").focus();
  await page.keyboard.type(title);
  await page.keyboard.press("Enter");
  await expect(row(page, title)).toBeVisible();
  await expect(page.getByLabel("New task title")).toBeFocused();
  // Into the table, to the last row, and open it
  await page.keyboard.press("Tab");
  await page.keyboard.press("End");
  // Tests running beside this one add tasks to the same project, so ours may not be last
  await expect(async () => {
    const focused = page.locator(".tasks [data-key]:focus");
    if (!(await focused.textContent())?.includes(title)) await page.keyboard.press("ArrowUp");
    await expect(row(page, title)).toBeFocused({ timeout: 100 });
  }).toPass({ timeout: 5000 });
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: title })).toBeFocused();
  // Close, title, status
  for (let i = 0; i < 3; i++) await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("listbox")).toBeVisible();
  await page.keyboard.type("Done");
  await page.keyboard.press("Enter");
  // At once, as a fast typist would
  await page.keyboard.press("Escape");
  await expect(titleField(page)).toHaveCount(0);
  await expect(row(page, title)).toBeFocused();
  await expect(row(page, title)).toContainText("Done");
});

test("nothing is cut off on a phone", async ({ browser }) => {
  const page = await open(browser, ADA, { viewport: { width: 320, height: 640 }, hasTouch: true });
  const title = unique("On a phone, a title long enough to wrap on to the next line");
  await addTask(page, title);
  const overflow = () =>
    page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
  expect(await overflow()).toBe(0);
  await row(page, title).tap();
  await expect(titleField(page)).toBeVisible();
  expect(await overflow()).toBe(0);
  await page.getByRole("button", { name: "Close" }).tap();
  await expect(row(page, title)).toBeVisible();
});
