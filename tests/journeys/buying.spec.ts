import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { sql } from "./database.ts";
import {
  address,
  addTask,
  createOrganization,
  createProject,
  pick,
  row,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

/** The gate of the commercial phase, in one go. */
test("a stranger signs up, pays, upgrades, takes everything along and cancels, all alone", async ({
  browser,
}) => {
  test.slow();
  const page = await visitor(browser);
  await signUp(page, address("vera"), "Vera Lind");
  const name = unique("Lind Works");
  await createOrganization(page, name);
  await createProject(page, "Harbor steps");
  await addTask(page, "Sketch the steps");
  const project = page.url();

  // The trial says until when, and what is used
  await page.getByRole("link", { name: "Plan", exact: true }).click();
  await expect(page.getByText(/^Free until/)).toBeVisible();
  await noProblems(page, "plan, in the trial");

  // Leaving the payment page changes nothing
  await pick(page, /Pay/, "Each month");
  const team = page.getByRole("region", { name: "Team" });
  await expect(team.getByText("$15 each month for you, before tax")).toBeVisible();
  // Budgets end with it, so it asks first
  await team.getByRole("button", { name: "Buy Team" }).click();
  await expect(page.getByRole("dialog").getByText(/Budgets and rates can be read/)).toBeVisible();
  await noProblems(page, "asking before a smaller plan");
  await page.getByRole("dialog").getByRole("button", { name: "Buy Team" }).click();
  await page.getByRole("link", { name: "Back" }).click();
  await expect(page.getByText(/^Free until/)).toBeVisible();

  await pick(page, /Pay/, "Each month");
  await team.getByRole("button", { name: "Buy Team" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Buy Team" }).click();
  await page.getByRole("button", { name: "Pay" }).click();
  await expect(page.getByText("Your subscription has started")).toBeVisible();
  await expect(team.getByText("Your plan")).toBeVisible();

  await page.getByRole("button", { name: "Change to Business" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Change to Business" }).click();
  await expect(page.getByRole("region", { name: "Business" }).getByText("Your plan")).toBeVisible();

  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const settings = page.url();
  const whole = page.getByRole("region", { name: "Export everything" });
  await whole.getByRole("button", { name: "Export everything" }).click();
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const ready = whole.getByRole("button", { name: "Download" });
  await expect(ready).toBeVisible({ timeout: 30_000 });

  await page.getByRole("link", { name: "Plan", exact: true }).click();
  await page.getByRole("button", { name: "Cancel the subscription" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel the subscription" }).click();
  await expect(page.getByText(/^Cancelled. You have everything until/)).toBeVisible();
  await page.getByRole("button", { name: "Keep the subscription" }).click();
  await page.getByRole("button", { name: "Cancel the subscription" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel the subscription" }).click();
  await expect(page.getByText(/^Cancelled. You have everything until/)).toBeVisible();

  // Closed by us, an owner still sees what they pay and can stop it
  sql(`UPDATE identity.organization SET status = 'suspended' WHERE name = '${name}'`);
  await page.goto(project);
  await expect(page.getByRole("heading", { name: `${name} is closed for now` })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open invoices and card" })).toBeVisible();
  await expect(page.getByText(/^Cancelled. Nothing more is charged/)).toBeVisible();
  await noProblems(page, "a closed organization that still pays");
  sql(`UPDATE identity.organization SET status = 'active' WHERE name = '${name}'`);

  // Its time runs out: everything can be read, nothing changed, and the way on is in sight
  sql(`UPDATE identity.organization SET ends_at = now() WHERE name = '${name}'`);
  await page.goto(project);
  await expect(page.getByText(/^The plan has ended/)).toBeVisible();
  await expect(row(page, "Sketch the steps")).toBeVisible();
  await noProblems(page, "a project once the plan has ended");
  // What is theirs stays theirs: the export still comes down, and another can be made
  await page.goto(settings);
  const [file] = await Promise.all([page.waitForEvent("download"), ready.click()]);
  const zip = readFileSync(await file.path());
  expect(zip.subarray(0, 2).toString()).toBe("PK");
  expect(zip.includes("json/tasks.json")).toBe(true);
  await whole.getByRole("button", { name: "Remove" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await whole.getByRole("button", { name: "Export everything" }).click();
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await expect(ready).toBeVisible({ timeout: 30_000 });
  await page.goto(project);
  await page.getByRole("link", { name: "Choose a plan" }).click();
  await expect(page.getByRole("heading", { name: "Plan", exact: true })).toBeVisible();
});
