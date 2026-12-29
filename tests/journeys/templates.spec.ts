/** A project becomes a template, the template a dated project, and that the next version. */
import { expect, test } from "@playwright/test";
import {
  addTask,
  addToProject,
  createProject,
  pick,
  row,
  take,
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
  await expect(member.getByRole("button", { name: /Owner$/ })).toHaveAccessibleDescription(
    "Planned for: Developer",
  );
  await noProblems(member, "a task planned for a role");
  if (shots) await member.screenshot({ path: `${shots}/planned-role.png` });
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

test("one of many plans is found by its field or by typing, looked into and used", async ({
  browser,
}) => {
  test.slow();
  const { owner } = await together(browser);
  await owner.getByRole("link", { name: "Templates" }).click();
  const fields = owner.getByRole("list", { name: "Fields of work" });
  const plans = owner.getByRole("list", { name: "From Stratum" });
  await expect(fields.getByRole("listitem")).toHaveCount(27);
  await noProblems(owner, "fields of work");

  // By field, and back the way one came
  await fields.getByRole("link", { name: "Events" }).click();
  await expect(plans.getByRole("listitem").filter({ hasText: "Conference" })).toBeVisible();
  await expect(owner.getByRole("heading", { name: "Events" })).toBeFocused();
  await noProblems(owner, "templates of one field");
  await owner.goBack();
  await expect(fields).toBeVisible();

  // By typing, with a word that is not in its name, and by keyboard alone
  const find = owner.getByRole("searchbox", { name: "Find a template" });
  await find.fill("castle in the air");
  await expect(owner.getByText(/^No template like that/)).toBeVisible();
  await find.fill("bride");
  await expect(owner.getByText("1 template found")).toBeVisible();
  await expect(plans).toContainText("Wedding");
  await find.press("Tab");
  await expect(owner.getByRole("link", { name: "Start a project from Wedding" })).toBeFocused();
  await owner.keyboard.press("Tab");
  await owner.keyboard.press("Enter");
  const inside = owner.getByRole("dialog", { name: "Wedding" });
  await expect(inside.getByRole("region", { name: "Guests" })).toContainText("Seating plan");
  await noProblems(owner, "inside a plan");
  await owner.keyboard.press("Escape");
  await expect(inside).toHaveCount(0);
  await expect(owner.getByRole("button", { name: "Look inside Wedding" })).toBeFocused();

  // The same on the form itself: a field narrows the list, and typing finds
  await owner.goto(`${new URL(owner.url()).pathname.replace("/templates", "")}/new-project`);
  await owner.getByLabel("Project name").fill("Summer fair");
  await pick(owner, /Start from/, "A template");
  await pick(owner, /Field of work/, "Events");
  const box = owner.getByRole("combobox", { name: "Template" });
  await box.fill("concert");
  await expect(owner.getByRole("option")).toHaveCount(1);
  await box.press("ArrowDown");
  await box.press("Enter");
  await expect(box).toHaveValue("Open-air festival");
  await expect(owner.getByRole("status").filter({ hasText: "32 tasks" })).toBeVisible();
  await owner.getByRole("button", { name: "Look inside Open-air festival" }).click();
  const festival = owner.getByRole("dialog", { name: "Open-air festival" });
  await expect(festival.getByRole("region", { name: "Production" })).toContainText(
    "Build the site",
  );
  await owner.keyboard.press("Escape");
  await noProblems(owner, "a project from one of many plans");

  // Nothing can be typed before the names are there, because it would be lost
  await owner.route("**/starters", async (route) => {
    await new Promise((done) => setTimeout(done, 1000));
    await route.continue();
  });
  await owner.reload();
  await owner.getByLabel("Project name").fill("Summer fair");
  await pick(owner, /Start from/, "A template");
  await expect(box).toBeDisabled();
  await box.fill("open concert");
  await take(owner.getByRole("option", { name: /Open-air festival/ }));

  // Another field takes away what is not in it
  await pick(owner, /Field of work/, "Legal");
  await expect(box).toHaveValue("");
  await expect(owner.getByRole("button", { name: "Create project" })).toBeDisabled();
  await pick(owner, /Field of work/, "All fields");
  await box.fill("festival");
  await take(owner.getByRole("option", { name: /Open-air festival/ }));
  await owner.getByLabel("Start", { exact: true }).fill("2031-03-03");
  await owner.getByRole("button", { name: "Create project" }).click();
  await expect(owner.getByRole("heading", { name: "Summer fair" })).toBeVisible();
  await owner.getByRole("link", { name: "List", exact: true }).click();
  await expect(row(owner, "Concept, size and dates")).toBeVisible();
});

test("a blank project does not wait for the plans", async ({ browser }) => {
  const { owner } = await together(browser);
  const asked: string[] = [];
  owner.on("request", (r) => {
    if (/\/(starters|templates)$/.test(r.url())) asked.push(r.url());
  });
  await owner.getByRole("link", { name: "New project" }).click();
  await expect(owner.getByLabel("Project name")).toBeVisible();
  await owner.waitForLoadState("networkidle");
  expect(asked).toEqual([]);
  await pick(owner, /Start from/, "A template");
  await expect(owner.getByRole("combobox", { name: "Template" })).toBeVisible();
  await expect.poll(() => asked.length).toBe(2);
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
