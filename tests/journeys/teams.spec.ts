/** ORG-5 and PRJ-4: from a team to a task, and off the project again. */
import { expect, type Page, test } from "@playwright/test";
import { ADA, addTask, BEN, createProject, open, row, unique } from "./people.ts";

const pick = async (page: Page, field: string | RegExp, option: string) => {
  await page.getByRole("button", { name: field }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
};

test("a team joins a project, takes a task, and loses it all when removed", async ({ browser }) => {
  const [ada, ben] = [await open(browser, ADA), await open(browser, BEN)];
  const [team, project, title] = [unique("Builders"), unique("Team work"), unique("Lay bricks")];

  await ada.getByRole("link", { name: "Teams", exact: true }).click();
  await ada.getByRole("button", { name: "New team" }).click();
  await ada.getByLabel("Name", { exact: true }).fill(team);
  await ada.getByRole("searchbox", { name: /Members/ }).fill("ben");
  await ada.getByRole("option", { name: /^Ben/ }).click();
  await ada.getByRole("button", { name: "Create team" }).click();
  await expect(ada.getByRole("row", { name: new RegExp(team) })).toContainText("Ben");

  await createProject(ada, project);
  const url = ada.url();
  await ben.goto(url);
  await expect(ben.getByRole("heading", { name: "Nothing here" })).toBeVisible();

  await ada.getByRole("link", { name: "Members", exact: true }).click();
  await ada.getByRole("combobox", { name: "Person or team" }).fill(team);
  await ada.getByRole("option", { name: `${team} (team)` }).click();
  await ada.getByRole("button", { name: "Add to project" }).click();
  const line = ada.getByRole("row", { name: new RegExp(team) });
  await expect(line).toContainText("Team");
  await ben.goto(url);
  await expect(ben.getByRole("heading", { name: project })).toBeVisible();

  // Someone who is here only through a team can be given a task
  await ada.getByRole("link", { name: "Tasks", exact: true }).click();
  await addTask(ada, title);
  await row(ada, title).click();
  await pick(ada, /Owner/, "Ben Okafor");
  await expect(row(ben, title)).toContainText("You");
  await ada.getByRole("button", { name: "Close" }).click();

  await ada.getByRole("link", { name: "Members", exact: true }).click();
  await pick(ada, new RegExp(`Role of ${team}`), "Viewer");
  await expect(ben.getByLabel("New task title")).toHaveCount(0);
  await line.getByRole("button", { name: `Remove ${team}` }).click();
  await ada.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(line).toHaveCount(0);
  await expect(ben.getByRole("heading", { name: "Nothing here" })).toBeVisible();
});

test("a project keeps its last lead", async ({ browser }) => {
  const ada = await open(browser, ADA);
  await createProject(ada, unique("One lead"));
  await ada.getByRole("link", { name: "Members", exact: true }).click();
  await ada.getByRole("button", { name: "Leave", exact: true }).click();
  await ada.getByRole("dialog").getByRole("button", { name: "Leave" }).click();
  await expect(ada.getByText("A project needs a lead")).toBeVisible();
});
