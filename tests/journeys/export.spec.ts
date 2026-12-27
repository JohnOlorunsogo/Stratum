import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import {
  address,
  addTask,
  createOrganization,
  createProject,
  letter,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

test("an owner takes everything along", async ({ browser }) => {
  test.slow();
  const page = await visitor(browser);
  const email = address("eva");
  await signUp(page, email, "Eva Lind");
  const firm = unique("Lind Studio");
  await createOrganization(page, firm);
  await createProject(page, "Boathouse");
  await addTask(page, "Measure the slipway");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const section = page.getByRole("region", { name: "Export everything" });
  await section.getByRole("button", { name: "Export everything" }).click();
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const done = section.getByRole("button", { name: "Download" });
  await expect(done).toBeVisible({ timeout: 30_000 });
  await noProblems(page, "exporting everything");
  const [file] = await Promise.all([page.waitForEvent("download"), done.click()]);
  expect(file.suggestedFilename()).toMatch(/^stratum-.*\.zip$/);
  const zip = readFileSync(await file.path());
  expect(zip.subarray(0, 2).toString()).toBe("PK");
  expect(zip.includes("json/tasks.json")).toBe(true);
  expect(await letter(email, "is ready")).toContain("/settings");

  await section.getByRole("button", { name: "Remove" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(done).toBeHidden();
  await expect(section.getByRole("button", { name: "Export everything" })).toBeEnabled();
});
