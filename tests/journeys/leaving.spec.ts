import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import {
  address,
  addTask,
  createOrganization,
  createProject,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

test("someone takes a copy of their data, and deletes their account", async ({ browser }) => {
  test.slow();
  const page = await visitor(browser);
  const email = address("nora");
  await signUp(page, email, "Nora Vik");
  const name = unique("Vik Studio");
  await createOrganization(page, name);
  await createProject(page, "Boat house");
  await addTask(page, "Draw the slipway");

  const project = page.url();
  await page.getByRole("link", { name: "Nora Vik" }).click();
  const yours = page.getByRole("region", { name: "Your data" });
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    yours.getByRole("button", { name: "Download a copy" }).click(),
  ]);
  const copy = JSON.parse(readFileSync(await file.path(), "utf8"));
  expect(copy.account[0].email).toBe(email);
  expect(copy.organizations[0].name).toBe(name);

  const leave = async (typed: string) => {
    await yours.getByRole("button", { name: "Delete your account" }).click();
    await page.getByLabel(`Type ${email} to go on`).fill(typed);
    await page.getByRole("button", { name: "Delete it for good" }).click();
  };
  await leave("someone@else.example");
  await expect(page.getByText("That is not the email address of this account")).toBeVisible();
  await noProblems(page, "asking before deleting an account");
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();

  // Nobody else could look after the organization
  await leave(email);
  await expect(page.getByText(`You are the only owner of ${name}`)).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();

  await page.goto(project);
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("button", { name: `Close ${name}` }).click();
  await page.getByLabel("Type its name to go on").fill(name);
  await page.getByRole("button", { name: "Close it" }).click();
  await expect(page.getByRole("heading", { name: `${name} was closed` })).toBeVisible();

  await page.goto("/account");
  await leave(email);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto("/account");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});
