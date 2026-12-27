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

test("an owner buys a plan, changes it, and cancels without anyone's help", async ({ browser }) => {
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

  await page.getByRole("button", { name: "Cancel the subscription" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel the subscription" }).click();
  await expect(page.getByText(/^Cancelled. You have everything until/)).toBeVisible();
  await page.getByRole("button", { name: "Keep the subscription" }).click();
  await expect(page.getByRole("button", { name: "Cancel the subscription" })).toBeVisible();

  // Its time runs out: everything can be read, nothing changed, and the way on is in sight
  sql(`UPDATE identity.organization SET ends_at = now() WHERE name = '${name}'`);
  await page.goto(project);
  await expect(page.getByText(/^The plan has ended/)).toBeVisible();
  await expect(row(page, "Sketch the steps")).toBeVisible();
  await noProblems(page, "a project once the plan has ended");
  await page.getByRole("link", { name: "Choose a plan" }).click();
  await expect(page.getByRole("heading", { name: "Plan", exact: true })).toBeVisible();
});
