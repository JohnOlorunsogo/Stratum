import { expect, type Page, test } from "@playwright/test";
import {
  address,
  addTask,
  choose,
  createOrganization,
  createProject,
  pick,
  signUp,
  titleField,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

const SHOTS = process.env.SHOTS;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};

/** A date like 2027-03-08, `days` after the first Monday of March 2027. */
const march = (days: number) => new Date(Date.UTC(2027, 2, 1 + days)).toISOString().slice(0, 10);

const bar = (page: Page, title: RegExp) =>
  page.getByRole("grid", { name: "Plan" }).getByRole("button", { name: title });

/** The names there begin with the number of the task. */
async function waitFor(page: Page, title: string) {
  const input = page.getByRole("combobox", { name: "Task to wait for" });
  await input.click();
  await input.pressSequentially(title);
  await page.getByRole("option", { name: new RegExp(`${title}$`) }).click();
}

async function dates(page: Page, title: string, start: string | null, due: string) {
  await page
    .getByRole("row", { name: new RegExp(title) })
    .getByText(title)
    .click();
  const panel = page.getByRole("complementary");
  await expect(titleField(page)).toHaveValue(title);
  if (start) {
    await panel.getByLabel("Start", { exact: true }).fill(start);
    await panel.getByLabel("Start", { exact: true }).blur();
  }
  await panel.getByLabel(start ? "Due" : "Date", { exact: true }).fill(due);
  await panel.getByLabel(start ? "Due" : "Date", { exact: true }).blur();
}

test("a plan: dependencies, a move and its effect, undo, baseline", async ({ browser }) => {
  test.setTimeout(90_000);
  const page = await visitor(browser, { viewport: { width: 1440, height: 1000 } });
  await signUp(page, address("plan"), "Pia Planner");
  await createOrganization(page, "Plan Works");
  await createProject(page, "Tower");
  for (const title of ["Draw", "Build", "Handover"]) await addTask(page, title);
  const panel = page.getByRole("complementary");

  await dates(page, "Draw", march(0), march(4));
  await dates(page, "Build", march(7), march(11));
  await page
    .getByRole("row", { name: /Handover/ })
    .getByText("Handover")
    .click();
  await panel.getByText(/^Milestone/).click();
  await expect(panel.getByLabel("Date", { exact: true })).toBeVisible();
  await dates(page, "Handover", null, march(11));
  for (const [title, before] of [
    ["Build", "Draw"],
    ["Handover", "Build"],
  ] as const) {
    await page
      .getByRole("row", { name: new RegExp(title) })
      .getByText(title)
      .click();
    await panel.getByRole("button", { name: "Add what it waits for" }).click();
    await waitFor(page, before);
    await panel.getByRole("button", { name: "Add", exact: true }).last().click();
    await expect(
      panel
        .getByRole("list", { name: "Waits for" })
        .getByRole("button", { name: before, exact: true }),
    ).toBeVisible();
  }
  await noProblems(page, "a task with dependencies");
  await shot(page, "plan-panel");
  // A circle is refused
  await page.getByRole("row", { name: /Draw/ }).getByText("Draw").click();
  await panel.getByRole("button", { name: "Add what it waits for" }).click();
  await waitFor(page, "Handover");
  await panel.getByRole("button", { name: "Add", exact: true }).last().click();
  await expect(panel.getByText(/circle|each other|itself/i)).toBeVisible();
  await panel.getByRole("button", { name: "Close" }).click();

  await page.getByRole("link", { name: "Gantt" }).click();
  await expect(page.getByText(/^Ends/)).toContainText("Mar");
  await expect(bar(page, /critical/)).toHaveCount(3);
  await page.getByRole("button", { name: "Start project" }).click();
  await expect(page.getByText(/as planned/)).toBeVisible();
  await noProblems(page, "the plan");
  await shot(page, "plan-gantt");

  // By keyboard: type later dates, see what they push, save
  await bar(page, /-1: /).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: /Dates of/ });
  await dialog.getByLabel("Due", { exact: true }).fill(march(8));
  await dialog.getByRole("button", { name: "See what else moves" }).focus();
  await page.keyboard.press("Enter");
  const trying = page.getByRole("region", { name: "New dates" });
  await expect(trying.getByText("2 more tasks move.")).toBeVisible();
  await trying.getByText("Show 3 tasks").click();
  await noProblems(page, "a move being tried");
  await shot(page, "plan-try");
  // Nothing is saved before Save
  await trying.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText(/as planned/)).toBeVisible();

  // By mouse: a week to the right
  const box = await bar(page, /-1: /).boundingBox();
  const next = await bar(page, /-2: /).boundingBox();
  if (!box || !next) throw new Error("no bars");
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(next.x + next.width / 2, box.y + box.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect(trying.getByText("2 more tasks move.")).toBeVisible();
  await trying.getByRole("button", { name: "Save new dates" }).click();
  await expect(page.getByText("3 tasks moved.")).toBeVisible();
  await expect(page.getByText(/7 days later than planned/)).toBeVisible();
  await shot(page, "plan-late");
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(page.getByText(/as planned/)).toBeVisible();

  // The same tasks in a month
  await page.getByRole("link", { name: "Calendar" }).click();
  const heading = page.getByRole("heading", { name: "March 2027" });
  for (let i = 0; i < 24 && !(await heading.isVisible()); i++)
    await page.getByRole("button", { name: "Later" }).click();
  await expect(page.getByRole("cell", { name: /12 March|March 12/ })).toContainText("Handover");
  await noProblems(page, "the calendar");
  await shot(page, "plan-calendar");
  await page.setViewportSize({ width: 390, height: 844 });
  await noProblems(page, "the calendar on a phone");
  await shot(page, "plan-calendar-phone");
  await page.getByRole("link", { name: "Gantt" }).click();
  await expect(page.getByRole("grid", { name: "Plan" })).toBeVisible();
  await noProblems(page, "the plan on a phone");
  await shot(page, "plan-phone");
});

test("working days and time off change what a plan needs", async ({ browser }) => {
  test.setTimeout(90_000);
  const page = await visitor(browser, { viewport: { width: 1440, height: 1000 } });
  await signUp(page, address("days"), "Dee Days");
  const org = await createOrganization(page, "Day Works");
  await page.goto(`/o/${org}/settings`);
  await page.getByRole("button", { name: "Add calendar" }).click();
  const dialog = page.getByRole("dialog", { name: "Add calendar" });
  await dialog.getByLabel("Name", { exact: true }).fill("Long weekends");
  await dialog.getByText("Friday", { exact: true }).click();
  await choose(page, "Public holidays of", "United Kingdom");
  await dialog.getByRole("button", { name: "Add public holidays" }).click();
  await expect(dialog.getByText(/holidays from \d{4} to \d{4} added/)).toBeVisible();
  await noProblems(page, "a calendar");
  await shot(page, "calendar-edit");
  await dialog.getByRole("button", { name: "Save calendar" }).click();
  await expect(page.getByText(/^Mon, Tue, Wed, Thu, \d+ holidays/)).toBeVisible();
  await noProblems(page, "working days");

  await page.goto("/account");
  await page.getByLabel("First day off").fill(march(7));
  await page.getByLabel("Last day off").fill(march(9));
  await page.getByRole("button", { name: "Add time off" }).click();
  await expect(page.getByRole("list", { name: "Time off" }).getByRole("listitem")).toHaveCount(1);
  await noProblems(page, "time off");
  await shot(page, "time-off");

  await page.goto(`/o/${org}`);
  await createProject(page, "Fence");
  await addTask(page, "Dig");
  await addTask(page, "Post");
  // Thursday, then the next working day is Monday, when Dee is away until Wednesday
  await dates(page, "Dig", march(3), march(3));
  await dates(page, "Post", march(3), march(3));
  const panel = page.getByRole("complementary");
  await panel.getByRole("button", { name: "Add what it waits for" }).click();
  await waitFor(page, "Dig");
  await panel.getByRole("button", { name: "Add", exact: true }).last().click();
  await expect(panel.getByRole("list", { name: "Waits for" })).toBeVisible();
  await panel.getByRole("button", { name: "Close" }).click();
  await page.getByRole("link", { name: "Gantt" }).click();
  await expect(page.getByText(/1 task lies earlier than what it waits for allows/)).toBeVisible();
  await page.getByRole("button", { name: "Show where it would go" }).click();
  const trying = page.getByRole("region", { name: "New dates" });
  await trying.getByText("Show 1 task").click();
  await expect(trying.getByRole("listitem")).toContainText(/11/);
  await trying.getByRole("button", { name: "Save new dates" }).click();
  await expect(page.getByText(/lies earlier/)).toBeHidden();
  await pick(page, "Show", "6 weeks");
});
