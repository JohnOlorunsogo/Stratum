/** Two ways through: a lead steers a project that costs more and takes longer than planned, and one
 * closes a finished project. TIM-1 to 4, BUD-1 to 4. */
import { readFile } from "node:fs/promises";
import type { Browser, Page } from "@playwright/test";
import {
  addTask,
  addToProject,
  choose,
  row,
  take,
  titleField,
  together,
  unique,
  waitFor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const SHOTS = process.env.SHOTS;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
};
const rail = (page: Page, name: string) => page.getByRole("navigation").getByRole("link", { name });

/** An owner who leads, and a member who works, on a project with a budget of EUR 1,000 and an hour
 * at EUR 100. */
async function priced(browser: Browser) {
  const both = await together(browser);
  const { owner, project } = both;
  await addToProject(owner, "Member Person");
  await owner.getByRole("link", { name: "Budget", exact: true }).click();
  await expect(owner.getByText("No budget is agreed yet.")).toBeVisible();
  await owner.getByRole("button", { name: "Set a budget" }).click();
  const dialog = owner.getByRole("dialog");
  await choose(owner, "Currency", "EUR Euro");
  await dialog.getByLabel(/^Amount/).fill("1,000");
  await dialog.getByLabel(/Tell leads/).fill("80, 100");
  await noProblems(owner, "setting a budget");
  await dialog.getByRole("button", { name: "Save budget" }).click();
  await expect(owner.getByText("0% used")).toBeVisible();
  await owner.getByRole("button", { name: "Change rates: This project" }).click();
  await dialog.getByLabel(/^An hour/).fill("100");
  await dialog.getByLabel("From", { exact: true }).fill("2020-01-01");
  await noProblems(owner, "setting rates");
  await shot(owner, "money-rates");
  await dialog.getByRole("button", { name: "Save rates" }).click();
  await expect(dialog).toHaveCount(0);
  return { ...both, budget: `${project}/budget` };
}

async function log(page: Page, time: string, note = "") {
  await page.getByLabel("Time worked").fill(time);
  if (note) await page.getByLabel("Note").fill(note);
  await page.getByRole("button", { name: "Save time" }).click();
  await expect(page.getByLabel("Time worked")).toHaveValue("");
}

async function dates(page: Page, title: string, start: string, due: string) {
  await row(page, title).click();
  await expect(titleField(page)).toHaveValue(title);
  await page.getByLabel("Start", { exact: true }).fill(start);
  await page.getByLabel("Start", { exact: true }).press("Enter");
  await page.getByLabel("Due", { exact: true }).fill(due);
  await page.getByLabel("Due", { exact: true }).press("Enter");
  await expect(page.getByLabel("Due", { exact: true })).toHaveValue(due);
}

test("steer: the budget and the end date warn a lead, who changes the plan", async ({
  browser,
}) => {
  test.setTimeout(120_000);
  const { owner, member, project, budget } = await priced(browser);
  const [draw, build] = [unique("Draw"), unique("Build")];
  await owner.goto(project);
  await addTask(owner, draw);
  await addTask(owner, build);
  await dates(owner, draw, "2031-03-03", "2031-03-05");
  await dates(owner, build, "2031-03-06", "2031-03-07");
  await owner.getByRole("button", { name: "Add what it waits for" }).click();
  await waitFor(owner, draw);
  await owner
    .getByRole("complementary")
    .getByRole("button", { name: "Add", exact: true })
    .last()
    .click();
  await expect(owner.getByRole("list", { name: "Waits for" })).toContainText(draw);
  await owner.keyboard.press("Escape");
  await owner.getByRole("link", { name: "Gantt" }).click();
  await expect(owner.getByText(/^Ends/)).toContainText("Mar 7");
  await owner.goto(budget);
  await expect(owner.getByText("Live", { exact: true })).toBeVisible();

  // The member works on a task, and the lead's page follows within a minute
  await member.goto(project);
  await row(member, draw).click();
  await member.getByRole("tab", { name: "Time" }).click();
  await member.getByRole("tabpanel").getByRole("button", { name: "Start timer" }).click();
  const timer = member.getByRole("region", { name: "Timer" });
  await expect(timer).toContainText(draw);
  await noProblems(member, "a task with a running timer");
  await shot(member, "money-timer");
  await timer.getByRole("button", { name: "Discard" }).click();
  await member.getByRole("button", { name: "Discard timer" }).click();
  await expect(timer).toHaveCount(0);

  const began = Date.now();
  await log(member, "8h 12m", "All rooms");
  await expect(owner.getByText("82% used")).toBeVisible({ timeout: 60_000 });
  console.log(`budget followed after ${Date.now() - began} ms`);
  await noProblems(owner, "a budget past its first level");
  await shot(owner, "money-budget");
  // Who only works on it sees no money
  await expect(member.getByText("of the budget is used")).toHaveCount(0);
  await expect(member.getByRole("link", { name: "Budget", exact: true })).toHaveCount(0);
  await expect(member.getByRole("link", { name: "Expenses", exact: true })).toBeVisible();

  // The task runs late, which moves the end
  await owner.getByRole("link", { name: "Tasks", exact: true }).click();
  await expect(owner.getByText("82% of the budget is used")).toBeVisible();
  await owner.getByRole("link", { name: "Gantt" }).click();
  const plan = owner.getByRole("grid", { name: "Plan" });
  const move = async (due: string) => {
    await plan.getByRole("button", { name: /-1: / }).click();
    const dialog = owner.getByRole("dialog", { name: /Dates of/ });
    await dialog.getByLabel("Due", { exact: true }).fill(due);
    await dialog.getByRole("button", { name: "See what else moves" }).click();
    await owner.getByRole("button", { name: "Save new dates" }).click();
  };
  await move("2031-03-07");
  await expect(owner.getByText(/^Ends/)).toContainText("Mar 11");
  // The lead gives it less time, and more money
  await move("2031-03-05");
  await owner.goto(budget);
  await owner.getByRole("button", { name: "Change budget" }).click();
  await owner
    .getByRole("dialog")
    .getByLabel(/^Amount/)
    .fill("1,640");
  await owner.getByRole("button", { name: "Save budget" }).click();
  await expect(owner.getByText("50% used")).toBeVisible();
});

test("close: hours are approved, billed to the cent, and the project is kept as a template", async ({
  browser,
}) => {
  test.setTimeout(120_000);
  const { owner, member, org, project, budget } = await priced(browser);
  const task = unique("Survey");
  await member.goto(project);
  await addTask(member, task);
  await row(member, task).click();
  await member.getByRole("tab", { name: "Time" }).click();
  // Each of these costs a part of a cent, and is rounded by itself
  for (const [time, note] of [
    ["1h 1m", "Site one"],
    ["2h 2m", "Site two"],
    ["7m", "Call"],
  ] as const) {
    await log(member, time, note);
  }
  await member.goto(budget);
  await member.getByRole("button", { name: "Add expense" }).click();
  await member.getByLabel("What for").fill("Train");
  await member.getByLabel("Amount in EUR").fill("42.35");
  const [chooser] = await Promise.all([
    member.waitForEvent("filechooser"),
    member.getByRole("button", { name: "Add receipt" }).click(),
  ]);
  await chooser.setFiles({ name: "Ticket.txt", mimeType: "text/plain", buffer: Buffer.from("42") });
  await expect(member.getByRole("button", { name: "Replace receipt" })).toBeVisible();
  await noProblems(member, "a new expense");
  await member.getByRole("button", { name: "Save expense" }).click();
  await expect(member.getByRole("list", { name: "Expenses" })).toContainText("€42.35");
  // It opens once it was checked, here without asking for it again
  const receipt = member.getByRole("button", { name: "Receipt of Train" });
  await expect(receipt).toBeVisible({ timeout: 20_000 });
  const [saved] = await Promise.all([member.waitForEvent("download"), receipt.click()]);
  expect(saved.suggestedFilename()).toBe("Ticket.txt");
  await shot(member, "money-expenses");

  await rail(member, "My time").click();
  await expect(member.getByText("3h 10m not submitted.")).toBeVisible();
  await noProblems(member, "my time");
  await shot(member, "money-week");
  await member.getByRole("button", { name: "Submit week" }).click();
  await expect(member.getByText(/Waiting for approval: Watched project/)).toBeVisible();

  // Returned with a reason, changed, and sent again
  const waiting = owner.getByRole("list", { name: "Weeks to approve" });
  await rail(owner, "Approvals").click();
  await waiting.getByRole("button", { name: /Review Member Person/ }).click();
  await noProblems(owner, "a week to approve");
  await shot(owner, "money-approve");
  await owner.getByRole("button", { name: "Return", exact: true }).click();
  await owner.getByLabel("What should change").fill("The call was longer");
  await owner.getByRole("button", { name: "Return", exact: true }).click();
  await expect(owner.getByRole("heading", { name: "Nothing waits for you" })).toBeVisible();
  await member.reload();
  await expect(member.getByText("The call was longer")).toBeVisible();
  await member.getByRole("button", { name: /Change 7m/ }).click();
  await member.getByRole("dialog").getByLabel("Time worked").fill("17m");
  await member.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await expect(member.getByText("3h 20m not submitted.")).toBeVisible();
  await member.getByRole("button", { name: "Submit week" }).click();
  await expect(member.getByText(/Waiting for approval: Watched/)).toBeVisible();
  await owner.reload();
  await waiting.getByRole("button", { name: /Review Member Person/ }).click();
  await owner.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(owner.getByRole("heading", { name: "Nothing waits for you" })).toBeVisible();
  await owner.goto(budget);
  await owner.getByRole("button", { name: "Approve Train" }).click();
  await expect(owner.getByRole("list", { name: "Expenses" })).toContainText("Approved");

  // 61, 122 and 17 minutes at EUR 100, each to the nearest cent, and the train
  const cents = [61, 122, 17].map((m) => Math.round((m * 10_000) / 60));
  const sum = cents.reduce((a, b) => a + b, 0) + 4235;
  const said = `€${(sum / 100).toFixed(2)}`;
  await rail(owner, "Billing").click();
  await expect(owner.getByText(said).first()).toBeVisible();
  await noProblems(owner, "billing");
  await owner.getByRole("button", { name: "Export for billing" }).click();
  await expect(owner.getByText("Nothing is left to bill.")).toBeVisible();
  const made = owner.getByRole("list", { name: "Billing exports" });
  await expect(made).toContainText(said);
  await shot(owner, "money-billing");
  for (const name of [/^Download the export/, /^Download every entry/]) {
    const [file] = await Promise.all([
      owner.waitForEvent("download"),
      made.getByRole("button", { name }).click(),
    ]);
    const [head, ...lines] = (await readFile(await file.path(), "utf8"))
      .replace(/^\uFEFF/, "")
      .trim()
      .split(/\r?\n/)
      .map((l) => l.replaceAll('"', "").split(","));
    const at = head?.findIndex((h) => /^amount/i.test(h)) ?? -1;
    expect(at, String(head)).toBeGreaterThan(-1);
    const total = lines.reduce((n, l) => n + Math.round(Number(l[at]) * 100), 0);
    expect(total).toBe(sum);
  }

  await owner.goto(`/o/${org}/p/${new URL(project).pathname.split("/")[4]}/overview`);
  await owner.getByRole("button", { name: "Save as template" }).click();
  await owner.getByLabel("Template name").fill("Survey work");
  const role = owner.getByRole("dialog").getByLabel(/Role of/);
  for (let i = 0; i < (await role.count()); i++) await role.nth(i).fill(`Role ${i + 1}`);
  await owner.getByRole("button", { name: "Save template" }).click();
  await expect(owner.getByRole("heading", { name: "Templates" })).toBeVisible();
  await owner.goto(project);
  await owner.getByRole("link", { name: "Setup", exact: true }).click();
  await owner.getByRole("button", { name: "Archive project" }).click();
  await owner.getByRole("button", { name: "Archive", exact: true }).click();
  await expect(owner.getByText("This project is archived.")).toBeVisible();
  // It is finished, and what it cost can still be read
  await owner.getByRole("link", { name: "Budget", exact: true }).click();
  await expect(owner.getByText("37% used")).toBeVisible();
  await expect(owner.getByRole("button", { name: "Change budget" })).toHaveCount(0);
});

test("rates for everyone, by job role, and one for a client", async ({ browser }) => {
  test.setTimeout(90_000);
  const { owner } = await together(browser);
  await rail(owner, "Rates").click();
  await owner.getByLabel("New job role").fill("Designer");
  await owner.getByRole("button", { name: "Add", exact: true }).click();
  await expect(owner.getByRole("list", { name: "Job roles", exact: true })).toContainText(
    "Designer",
  );
  await owner.getByRole("button", { name: "Change the job role of Member Person" }).click();
  const dialog = owner.getByRole("dialog");
  await choose(owner, "Job role", "Designer");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(owner.getByRole("list", { name: "People and job roles" })).toContainText("Designer");
  await choose(owner, "Add rates in another currency", "EUR Euro");
  await owner.getByRole("button", { name: /Change rates: Usual rates in EUR/ }).click();
  await dialog.getByLabel(/^An hour/).fill("90");
  await dialog.getByRole("button", { name: "Add rate" }).click();
  const whose = dialog.getByRole("combobox", { name: "For" }).last();
  // As a person would: get there, then type. A scroll closes the list
  await whose.click();
  await whose.pressSequentially("Desig");
  await take(owner.getByRole("option", { name: "Designer (job role)" }));
  await dialog
    .getByLabel(/^An hour/)
    .last()
    .fill("110.50");
  await dialog.getByRole("button", { name: "Save rates" }).click();
  const usual = owner.getByRole("region", { name: "Rates: Usual rates in EUR" });
  await expect(usual.getByRole("row", { name: /Designer/ })).toContainText("€110.50");
  await expect(usual.getByRole("row", { name: /Everyone else/ })).toContainText("€90");
  await noProblems(owner, "rates");
  await shot(owner, "money-usual");

  await rail(owner, "Clients").click();
  await owner.getByRole("button", { name: "New client" }).click();
  await owner.getByLabel("Name", { exact: true }).fill("Acme");
  await choose(owner, "Currency", "EUR Euro");
  await owner.getByRole("button", { name: "Add client" }).click();
  await owner.getByRole("button", { name: /Change rates: Rates in EUR/ }).click();
  await dialog.getByLabel(/^An hour/).fill("120");
  await dialog.getByRole("button", { name: "Save rates" }).click();
  await expect(owner.getByRole("region", { name: "Rates: Rates in EUR" })).toContainText("€120");
  await rail(owner, "Audit log").click();
  await expect(owner.getByRole("table").getByText("Rates changed").first()).toBeVisible();

  // All of it on a phone and in the dark
  await owner.setViewportSize({ width: 375, height: 812 });
  await owner.emulateMedia({ colorScheme: "dark" });
  const here = new URL(owner.url()).pathname.split("/").slice(0, 3).join("/");
  for (const path of ["time", "approvals", "billing", "rates"]) {
    await owner.goto(`${here}/${path}`);
    await expect(owner.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(owner.getByText(/^Loading/)).toHaveCount(0);
    await noProblems(owner, `${path} on a phone`);
    const wide = await owner.evaluate(() => document.documentElement.scrollWidth);
    expect(wide, path).toBeLessThanOrEqual(375);
    await shot(owner, `money-phone-${path}`);
  }
});
