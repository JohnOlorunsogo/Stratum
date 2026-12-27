import { expect, test } from "@playwright/test";
import { sql } from "./database.ts";
import {
  address,
  addTask,
  createOrganization,
  createProject,
  row,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

test("an owner closes the organization and takes that back, until it is too late", async ({
  browser,
}) => {
  test.slow();
  const page = await visitor(browser);
  await signUp(page, address("otto"), "Otto Brandt");
  const name = unique("Brandt Rooms");
  await createOrganization(page, name);
  await createProject(page, "Garden room");
  await addTask(page, "Measure the garden");
  const project = page.url();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const settings = page.url();

  const close = async (typed: string) => {
    await page.getByRole("button", { name: `Close ${name}` }).click();
    const sure = page.getByRole("dialog");
    await sure.getByLabel("Type its name to go on").fill(typed);
    await sure.getByRole("button", { name: "Close it" }).click();
    return sure;
  };
  const sure = await close("Something else");
  await expect(sure.getByText("That is not the name of this organization")).toBeVisible();
  await noProblems(page, "asking before closing an organization");
  await sure.getByRole("button", { name: "Cancel" }).click();
  await close(name);

  const closed = page.getByRole("heading", { name: `${name} was closed` });
  await expect(closed).toBeVisible();
  await expect(page.getByText(/everything in it is deleted/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Export everything" })).toBeVisible();
  await noProblems(page, "a closed organization");
  await page.goto(project);
  await expect(closed).toBeVisible();

  await page.getByRole("button", { name: `Keep ${name}` }).click();
  await expect(row(page, "Measure the garden")).toBeVisible();

  // Closed again, and its time runs out: from here on nobody can take it back
  await page.goto(settings);
  await close(name);
  await expect(closed).toBeVisible();
  sql(`UPDATE identity.organization SET closes_at = now() WHERE name = '${name}'`);
  await page.getByRole("button", { name: `Keep ${name}` }).click();
  await expect(page.getByText(/too late/i)).toBeVisible();
});
