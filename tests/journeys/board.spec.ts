import type { Locator, Page } from "@playwright/test";
import { addTask, addToProject, row, titleField, together, unique } from "./people.ts";
import { expect, test } from "./test.ts";

const column = (page: Page, name: string) => page.getByRole("grid", { name, exact: true });
const card = (page: Page, where: string, title: string) =>
  // While a card is held, the lines around it carry its title too
  column(page, where).getByRole("row", { name: new RegExp(`^\\S+ ${title}$`) });
const titles = (page: Page, where: string) => column(page, where).locator(".title").allInnerTexts();
const toBoard = async (page: Page) => {
  await page.getByRole("link", { name: "Board", exact: true }).click();
  await expect(column(page, "Backlog")).toBeVisible();
};

const sideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

/** To the top edge of a card or column. In small steps, as a hand would: the browser starts a drag
 * only after some movement. */
async function drag(page: Page, from: Locator, to: Locator) {
  const [a, b] = [await from.boundingBox(), await to.boundingBox()];
  if (!a || !b) throw new Error("not on screen");
  await page.mouse.move(a.x + 60, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(a.x + 80, a.y + a.height / 2, { steps: 3 });
  const y = b.y + 3;
  await page.mouse.move(b.x + 60, y - 2, { steps: 5 });
  await page.mouse.move(b.x + 60, y);
  await page.mouse.up();
}

test("cards move by mouse, and other boards follow", async ({ browser }) => {
  const { owner, member } = await together(browser);
  for (const page of [owner, member]) await page.setViewportSize({ width: 1700, height: 900 });
  const [a, b, c] = [unique("Alpha"), unique("Bravo"), unique("Charlie")];
  for (const t of [a, b, c]) await addTask(owner, t);
  await toBoard(owner);
  await toBoard(member);
  await expect(card(member, "Backlog", c)).toBeVisible();

  // Within a column
  await drag(owner, card(owner, "Backlog", c), card(owner, "Backlog", a));
  await expect.poll(() => titles(owner, "Backlog")).toEqual([c, a, b]);
  await expect.poll(() => titles(member, "Backlog")).toEqual([c, a, b]);
  // To an empty one, then next to a card there
  await drag(owner, card(owner, "Backlog", a), column(owner, "Done"));
  await expect(card(member, "Done", a)).toBeVisible();
  await drag(owner, card(owner, "Backlog", b), card(owner, "Done", a));
  await expect.poll(() => titles(member, "Done")).toEqual([b, a]);
  // It was saved, not only shown
  await owner.reload();
  await expect.poll(() => titles(owner, "Done")).toEqual([b, a]);

  // Someone who is not on the project opens a card but cannot move it
  await expect(member.getByRole("button", { name: /^Move/ })).toHaveCount(0);
  await drag(member, card(member, "Done", b), card(member, "Backlog", c));
  await member.waitForTimeout(300);
  expect(await titles(member, "Done")).toEqual([b, a]);
  await card(member, "Done", b).click();
  await expect(member.getByText("You can read this task but not change it.")).toBeVisible();
});

test("the board works by keyboard alone", async ({ browser }) => {
  const { owner: page } = await together(browser);
  const [a, b] = [unique("First"), unique("Second")];
  await addTask(page, a);
  await addTask(page, b);
  await page.getByRole("link", { name: "Board", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(card(page, "Backlog", a)).toBeVisible();
  // The columns scroll, the page does not
  expect(await sideways(page)).toBe(0);
  // Past the other ways to show the tasks
  for (const _ of ["Gantt", "Calendar", "the first card"]) await page.keyboard.press("Tab");
  await expect(card(page, "Backlog", a)).toBeFocused();
  // Open and close: back on the same card
  await page.keyboard.press("Enter");
  await expect(titleField(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(card(page, "Backlog", a)).toBeFocused();
  // Pick it up, go to the next column, put it down
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("button", { name: new RegExp(`Move .*${a}`) })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator(".drop-line[data-drop-target]")).toHaveCount(1);
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(card(page, "Ready", a)).toBeVisible();
  await expect.poll(() => titles(page, "Backlog")).toEqual([b]);
  await expect(column(page, "Ready").locator(":focus")).toHaveCount(1);
  // Changing one's mind
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Escape");
  await expect(card(page, "Ready", a)).toBeVisible();
});

test("two people moving one card see both choices", async ({ browser }) => {
  const { owner, org } = await together(browser);
  const title = unique("Contested");
  await addTask(owner, title);
  await toBoard(owner);
  const project = new URL(owner.url()).pathname.split("/")[4];
  const view = await (await owner.request.get(`/v1/orgs/${org}/projects/${project}`)).json();
  const status = (name: string) => view.statuses.find((s: { name: string }) => s.name === name).id;
  // Someone else gets there between letting go of the card and the server hearing of it
  let first = true;
  await owner.route(/\/tasks\/[^/]+$/, async (route) => {
    if (route.request().method() !== "PATCH" || !first) return route.fallback();
    first = false;
    const url = route.request().url();
    const task = await (await owner.request.get(url)).json();
    const r = await owner.request.patch(url, {
      data: { status_id: status("Done") },
      headers: { "if-match": `"${task.version}"`, origin: new URL(url).origin },
    });
    expect(r.status()).toBe(200);
    await route.continue();
  });
  await drag(owner, card(owner, "Backlog", title), column(owner, "Ready"));
  await expect(owner.getByText(/Someone moved .* first/)).toBeVisible();
  await expect(card(owner, "Done", title)).toBeVisible();
  await owner.getByRole("button", { name: "Use mine" }).click();
  await expect(card(owner, "Ready", title)).toBeVisible();
  await owner.reload();
  await expect(card(owner, "Ready", title)).toBeVisible();
});

test("a card the server refuses goes back", async ({ browser }) => {
  const { owner, member } = await together(browser);
  await addToProject(owner, "Member Person");
  const title = unique("Refused");
  await addTask(owner, title);
  await toBoard(owner);
  await owner.route(/\/tasks\/[^/]+$/, (route) =>
    route.request().method() === "PATCH" ? route.abort() : route.fallback(),
  );
  await drag(owner, card(owner, "Backlog", title), column(owner, "Ready"));
  await expect(owner.getByText("The card went back")).toBeVisible();
  await expect(card(owner, "Backlog", title)).toBeVisible();
  await expect(row(member, title)).toContainText("Backlog");
});
