/** TSK-4, TSK-9 and PRJ-7: statuses, the trash, archiving, exporting and deleting. */
import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { ADA, addTask, BEN, createProject, open, pick, row, unique } from "./people.ts";

test("a deleted task leaves every screen, and comes back with its subtasks", async ({
  browser,
}) => {
  const [ada, ben] = await Promise.all([open(browser, ADA), open(browser, BEN)]);
  const [title, part] = [unique("Unwanted"), unique("Part")];
  await addTask(ada, title);
  await row(ada, title).click();
  await ada.getByLabel("New subtask title").fill(part);
  await ada.getByLabel("New subtask title").press("Enter");
  await expect(row(ben, part)).toBeVisible();
  // Ben did not create it
  await row(ben, title).click();
  await expect(ben.getByRole("button", { name: "Close" })).toBeVisible();
  await expect(ben.getByRole("button", { name: "Delete task" })).toHaveCount(0);

  await ada.getByRole("button", { name: "Delete task" }).click();
  await expect(ada.getByRole("alertdialog").or(ada.getByRole("dialog"))).toContainText(
    "Its subtasks go with it",
  );
  // Changing your mind closes only the question
  await ada.keyboard.press("Escape");
  await expect(ada.getByRole("button", { name: "Delete task" })).toBeVisible();
  await ada.getByRole("button", { name: "Delete task" }).click();
  await ada.getByRole("button", { name: "Delete", exact: true }).click();
  for (const page of [ada, ben]) {
    await expect(row(page, title)).toHaveCount(0);
    await expect(row(page, part)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Close" })).toHaveCount(0);
  }

  await ada.getByRole("link", { name: "Trash", exact: true }).click();
  const line = ada.getByRole("listitem").filter({ hasText: title });
  await expect(line).toContainText("With 1 subtask. Deleted by you");
  await line.getByRole("button", { name: /Restore/ }).click();
  await expect(line).toHaveCount(0);
  await expect(row(ben, title)).toContainText("0 of 1 done");
  await expect(row(ben, part)).toBeVisible();
});

test("a lead shapes the statuses, and tasks follow", async ({ browser }) => {
  const ada = await open(browser, ADA);
  await createProject(ada, unique("Flow"));
  const url = ada.url();
  await addTask(ada, "Poster");
  await row(ada, "Poster").click();
  await pick(ada, /Status/, "Ready");
  await ada.getByRole("link", { name: "Setup", exact: true }).click();
  const list = ada.getByRole("list", { name: "Statuses" });
  await ada.getByLabel("New status").fill("In review");
  await ada.getByRole("button", { name: "Add status" }).click();
  await expect(list.getByRole("listitem")).toHaveCount(6);
  await expect(list.getByRole("listitem").nth(3)).toContainText("In review");
  await ada.getByRole("button", { name: "Move In review up" }).click();
  await expect(list.getByRole("listitem").nth(2)).toContainText("In review");
  await ada.getByRole("button", { name: "Rename In review" }).click();
  await ada.getByRole("dialog").getByLabel("Name").fill("Checking");
  await ada.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await expect(list).toContainText("Checking");
  await ada.getByRole("button", { name: "Remove Ready" }).click();
  await pick(ada, /Its tasks go to/, "Checking");
  await ada.getByRole("button", { name: "Remove status" }).click();
  await expect(list.getByRole("listitem")).toHaveCount(5);
  await ada.goto(url);
  await expect(row(ada, "Poster")).toContainText("Checking");
});

test("a project is exported, archived, deleted and restored", async ({ browser }) => {
  const ada = await open(browser, ADA);
  const name = unique("Finished");
  await createProject(ada, name);
  const url = ada.url();
  await addTask(ada, "Last thing");
  await ada.getByRole("link", { name: "Setup", exact: true }).click();
  const [file] = await Promise.all([
    ada.waitForEvent("download"),
    ada.getByRole("button", { name: "Export project" }).click(),
  ]);
  expect(file.suggestedFilename()).toMatch(/\.zip$/);
  expect((await readFile(await file.path())).subarray(0, 2).toString()).toBe("PK");

  await ada.getByRole("button", { name: "Archive project" }).click();
  await ada.getByRole("button", { name: "Archive", exact: true }).click();
  await expect(ada.getByText("This project is archived.")).toBeVisible();
  await ada.getByRole("link", { name: "Tasks", exact: true }).click();
  await expect(row(ada, "Last thing")).toBeVisible();
  await expect(ada.getByLabel("New task title")).toHaveCount(0);
  await row(ada, "Last thing").click();
  await expect(ada.getByText("You can read this task but not change it.")).toBeVisible();

  await ada.getByRole("link", { name: "All projects" }).click();
  await ada.getByLabel("Find a project").fill(name);
  await expect(ada.getByText("Nothing found")).toBeVisible();
  await pick(ada, /^Status|Any status/, "Archived");
  await ada.getByRole("table").getByRole("link", { name }).click();
  await ada.getByRole("link", { name: "Setup", exact: true }).click();
  await ada.getByRole("button", { name: "Take out of the archive" }).click();
  await expect(ada.getByText("This project is archived.")).toHaveCount(0);

  await ada.getByRole("button", { name: "Delete project" }).click();
  await ada.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(ada.getByRole("heading", { name: "Projects", level: 1 })).toBeVisible();
  await ada.goto(url);
  await expect(ada.getByRole("heading", { name: "Nothing here" })).toBeVisible();
  await ada.getByRole("link", { name: "All projects" }).click();
  await ada.getByRole("button", { name: `Restore ${name}` }).click();
  await expect(ada.getByRole("button", { name: `Restore ${name}` })).toHaveCount(0);
  await ada.goto(url);
  await expect(row(ada, "Last thing")).toBeVisible();
});
