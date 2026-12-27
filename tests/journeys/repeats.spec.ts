/** A task that comes every other week: set, changed, seen in its history, and stopped. */
import { expect, test } from "@playwright/test";
import {
  address,
  addTask,
  createOrganization,
  createProject,
  pick,
  signUp,
  titleField,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

const SHOTS = process.env.SHOTS;

test("a task repeats every other week until it is told to stop", async ({ browser }) => {
  const page = await visitor(browser);
  await signUp(page, address("repeat"), "Repeat Person");
  await createOrganization(page, "Rhythm");
  await createProject(page, "Upkeep");
  const title = unique("Backups");
  await addTask(page, title);
  const panel = page.getByRole("complementary");
  if (!(await panel.isVisible())) await page.getByRole("row", { name: title }).click();
  await expect(titleField(page)).toHaveValue(title);
  const part = panel.getByRole("region", { name: "Repeats" });
  await expect(part).toContainText("Give it a date first");

  await panel.getByLabel("Due", { exact: true }).fill("2031-03-03");
  await panel.getByLabel("Due", { exact: true }).blur();
  // From here on by keyboard
  const start = part.getByRole("button", { name: "Repeat this task" });
  await start.focus();
  await page.keyboard.press("Enter");
  await expect(part.getByLabel("Every")).toBeFocused();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type("2");
  await expect(part.getByRole("checkbox", { name: "Monday" })).toBeChecked();
  for (let i = 0; i < 5; i++) await page.keyboard.press("Tab");
  await expect(part.getByRole("checkbox", { name: "Thursday" })).toBeFocused();
  await page.keyboard.press("Space");
  await noProblems(page, "how a task repeats");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/repeat-how.png` });
  await page.keyboard.press("Enter");
  await expect(part).toContainText("Every 2 weeks on Monday and Thursday");
  await expect(part).toContainText("Next: Mar 6");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/repeat-said.png` });

  await part.getByRole("button", { name: "Change how it repeats" }).click();
  await pick(page, "Counted in", "Months");
  await part.getByRole("button", { name: "Save" }).click();
  await expect(part).toContainText("Every 2 months");
  await part.getByRole("button", { name: "Change how it repeats" }).click();
  await part.getByRole("button", { name: "Stop repeating" }).click();
  await expect(part.getByRole("button", { name: "Repeat this task" })).toBeVisible();
  await panel.getByRole("tab", { name: "History" }).click();
  await expect(panel.getByRole("list", { name: "History" })).toContainText(
    /Repeats: Every 2 months.*became.*nothing/,
  );
});
