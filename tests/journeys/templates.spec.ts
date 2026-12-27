/** A project becomes a template, the template a dated project, and that the next version. */
import { expect, test } from "@playwright/test";
import {
  addTask,
  addToProject,
  createProject,
  pick,
  row,
  titleField,
  together,
  unique,
  waitFor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

const shots = process.env.SHOTS;

test("a project becomes a template, and the template a dated plan", async ({ browser }) => {
  test.slow();
  const { owner, member } = await together(browser);
  const shot = async (name: string) => {
    if (shots) await owner.screenshot({ path: `${shots}/${name}.png` });
  };
  await addToProject(owner, "Member Person");
  const [draw, build] = [unique("Draw"), unique("Build")];
  await addTask(owner, draw);
  await addTask(owner, build);
  const date = async (title: string, start: string, due: string) => {
    await row(owner, title).click();
    await owner.getByLabel("Start").fill(start);
    await owner.getByLabel("Start").press("Enter");
    await owner.getByLabel("Due").fill(due);
    await owner.getByLabel("Due").press("Enter");
    await expect(owner.getByLabel("Due")).toHaveValue(due);
  };
  await date(draw, "2031-03-03", "2031-03-05");
  await pick(owner, /Owner$/, "Member Person");
  await owner.keyboard.press("Escape");
  await date(build, "2031-03-06", "2031-03-07");
  const panel = owner.getByRole("complementary");
  await panel.getByRole("button", { name: "Add what it waits for" }).click();
  await waitFor(owner, draw);
  await panel.getByRole("button", { name: "Add", exact: true }).last().click();
  await expect(owner.getByRole("list", { name: "Waits for" })).toContainText(draw);
  await owner.keyboard.press("Escape");
  await expect(titleField(owner)).toHaveCount(0);

  // Saved with roles where the names were
  await owner.getByRole("link", { name: "Overview" }).click();
  await owner.getByRole("button", { name: "Save as template" }).click();
  const dialog = owner.getByRole("dialog");
  await dialog.getByLabel("Template name").fill("Small site");
  const save = dialog.getByRole("button", { name: "Save template" });
  await expect(save).toBeDisabled();
  await dialog.getByLabel(/Role of Owner Person/).fill("Developer");
  await dialog.getByLabel(/Role of Member Person/).fill("Designer");
  await noProblems(owner, "saving a template");
  await shot("template-save");
  await save.click();
  await expect(owner.getByRole("heading", { name: "Templates" })).toBeVisible();
  const line = owner.getByRole("list", { name: "Templates" }).getByRole("listitem");
  await expect(line).toContainText("Version 1: 2 tasks over 5 working days, 2 roles");
  await noProblems(owner, "templates");
  await shot("templates");

  // A member uses it. The dates follow from the start, over the weekend
  await member.getByRole("link", { name: "Templates" }).click();
  await member.getByRole("link", { name: "Start a project from Small site" }).click();
  await member.getByLabel("Project name").fill("Second site");
  await member.getByLabel("Start", { exact: true }).fill("2031-04-03");
  await pick(member, /Designer, 1 task/, "Member Person (you)");
  await noProblems(member, "a project from a template");
  if (shots) await member.screenshot({ path: `${shots}/new-project.png`, fullPage: true });
  await member.getByRole("button", { name: "Create project" }).click();
  await expect(member.getByRole("heading", { name: "Second site" })).toBeVisible();
  const plan = member.getByRole("grid", { name: "Plan" });
  await expect(plan.getByRole("button", { name: /Apr 3 to Apr 7/ })).toBeVisible();
  await member.getByRole("link", { name: "List", exact: true }).click();
  await expect(row(member, draw)).toContainText("You");
  await expect(row(member, build)).toContainText("Developer");
  await row(member, build).click();
  await expect(member.getByLabel("Start")).toHaveValue("2031-04-08");
  await expect(member.getByLabel("Due")).toHaveValue("2031-04-09");
  await member.keyboard.press("Escape");

  // One more task, and back into the template as its next version
  await owner.goto(member.url().split("?")[0] ?? "");
  await expect(owner.getByRole("heading", { name: "Nothing here" })).toBeVisible();
  await owner.goBack();
  await owner.getByRole("link", { name: "Start a project from Small site" }).click();
  await owner.getByLabel("Project name").fill("Better site");
  await owner.getByRole("button", { name: "Create project" }).click();
  await expect(owner.getByRole("heading", { name: "Better site" })).toBeVisible();
  await owner.getByRole("link", { name: "List", exact: true }).click();
  await addTask(owner, unique("Check"));
  await owner.getByRole("link", { name: "Overview" }).click();
  await expect(owner.getByText("Made from Small site, version 1.")).toBeVisible();
  await owner.getByRole("button", { name: "Save as template" }).click();
  await expect(dialog.getByRole("button", { name: /Version 2 of Small site/ })).toBeVisible();
  await expect(dialog.getByLabel(/^Designer/)).toHaveValue("Designer");
  await dialog.getByLabel(/Role of/).fill("Developer");
  await save.click();
  await expect(line).toContainText("Version 2: 3 tasks");
  await owner.getByRole("button", { name: "Versions of Small site" }).click();
  await expect(dialog.getByRole("listitem")).toHaveCount(2);
  await noProblems(owner, "versions of a template");
});

test("a project is copied, with the people who did it", async ({ browser }) => {
  const { owner } = await together(browser);
  await createProject(owner, "First time");
  await addTask(owner, "Write it down");
  await owner.getByRole("link", { name: "Overview" }).click();
  await owner.getByRole("link", { name: "Copy this project" }).click();
  await owner.getByLabel("Project name").fill("Once more");
  await expect(owner.getByText(/^1 task, 1 role\./)).toBeVisible();
  await expect(owner.getByRole("button", { name: /\(you\) Work of/ })).toBeVisible();
  await owner.getByRole("button", { name: "Create project" }).click();
  await expect(owner.getByRole("heading", { name: "Once more" })).toBeVisible();
  await expect(row(owner, "Write it down")).toBeVisible();
});
