/** TSK-1, 2, 3 and 10: what a task holds, who helps, its subtasks and its history. */
import type { Page } from "@playwright/test";
import {
  ADA,
  addTask,
  BEN,
  choose,
  createProject,
  open,
  pick,
  reach,
  row,
  take,
  unique,
} from "./people.ts";
import { expect, test } from "./test.ts";

const editor = (page: Page) => page.getByRole("textbox", { name: "Description" });
const panel = (page: Page) => page.getByRole("complementary").filter({ hasText: "History" });

test("Escape closes a task wherever the focus is, and a field or a list closes first", async ({
  browser,
}) => {
  const ada = await open(browser, ADA);
  const title = unique("Closed by Escape");
  await addTask(ada, title);
  const closed = () => expect(panel(ada)).toHaveCount(0);
  const reopen = async () => {
    await row(ada, title).click();
    await expect(panel(ada)).toBeVisible();
  };
  await reopen();
  await ada.keyboard.press("Escape");
  await closed();

  // In the list behind it, where someone may have clicked since
  await reopen();
  await row(ada, title).getByRole("checkbox").focus();
  await ada.keyboard.press("Escape");
  await closed();
  await reopen();
  await ada.getByRole("link", { name: "My Work" }).focus();
  await ada.keyboard.press("Escape");
  await closed();

  // What is open on top closes alone, and words being typed elsewhere stay with their field
  await reopen();
  await panel(ada)
    .getByRole("button", { name: /Status/ })
    .click();
  await expect(ada.getByRole("listbox")).toBeVisible();
  await ada.keyboard.press("Escape");
  await expect(ada.getByRole("listbox")).toHaveCount(0);
  await expect(panel(ada)).toBeVisible();
  await ada.getByLabel("New task title").fill("Not yet");
  await ada.keyboard.press("Escape");
  await expect(panel(ada)).toBeVisible();
});

test("a description is written, linked and read by others", async ({ browser }) => {
  const [ada, ben] = await Promise.all([open(browser, ADA), open(browser, BEN)]);
  const title = unique("Described");
  await addTask(ada, title);
  await row(ada, title).click();
  await reach(ben, title);
  await row(ben, title).click();
  await ada.getByRole("button", { name: "Add description" }).click();
  await ada.getByRole("button", { name: "Heading", exact: true }).click();
  await editor(ada).pressSequentially("Aim");
  await ada.keyboard.press("Enter");
  await ada.getByRole("button", { name: "Bulleted list" }).click();
  await editor(ada).pressSequentially("First point");
  await ada.keyboard.press("Enter");
  await ada.getByRole("button", { name: "Bold" }).click();
  await editor(ada).pressSequentially("Strong point");
  await ada.keyboard.press("Enter");
  await ada.getByRole("button", { name: "Link", exact: true }).click();
  await ada.getByLabel("Address").fill("javascript:alert(1)");
  await expect(ada.getByRole("button", { name: "Save link" })).toBeDisabled();
  await ada.getByLabel("Address").fill("example.test/brief");
  await ada.getByRole("button", { name: "Save link" }).click();
  await expect(editor(ada)).toContainText("example.test/brief");
  // Escape inside the editor does not throw the words away, nor does looking at another task
  await editor(ada).press("Escape");
  await expect(editor(ada)).toBeVisible();
  await ada.getByRole("button", { name: "Close" }).click();
  await row(ada, title).click();
  await expect(editor(ada)).toContainText("Strong point");
  await ada.getByRole("button", { name: "Save description" }).click();

  await expect(panel(ben).getByRole("heading", { name: "Aim" })).toBeVisible();
  await expect(panel(ben).getByRole("listitem").filter({ hasText: "First point" })).toBeVisible();
  await expect(panel(ben).locator("strong", { hasText: "Strong point" })).toBeVisible();
  await expect(panel(ben).getByRole("link", { name: "example.test/brief" })).toHaveAttribute(
    "href",
    "https://example.test/brief",
  );
  // Ben neither owns nor helps with it
  await expect(ben.getByRole("button", { name: "Edit description" })).toHaveCount(0);
});

test("two people writing one description: the second chooses", async ({ browser }) => {
  const [one, two] = await Promise.all([open(browser, ADA), open(browser, ADA)]);
  const title = unique("Rewritten");
  await addTask(one, title);
  for (const page of [one, two]) {
    await reach(page, title);
    await row(page, title).click();
    await page.getByRole("button", { name: "Add description" }).click();
    await editor(page).fill(page === one ? "Version one" : "Version two");
  }
  await one.getByRole("button", { name: "Save description" }).click();
  await expect(one.getByRole("button", { name: "Edit description" })).toBeVisible();
  await two.getByRole("button", { name: "Save description" }).click();
  await expect(two.getByRole("alert")).toContainText("Version one");
  await expect(two.getByRole("alert")).toContainText("Version two");
  await two.getByRole("button", { name: "Use mine" }).click();
  await expect(panel(one)).toContainText("Version two");
  // Both versions are in the history
  await one.getByRole("tab", { name: "History" }).click();
  await one.getByText("Description changed").first().click();
  await expect(one.getByRole("list", { name: "History" })).toContainText("Version one");
});

test("helpers, labels, an estimate and subtasks, with the history of it all", async ({
  browser,
}) => {
  const [ada, ben] = [await open(browser, ADA), await open(browser, BEN)];
  await createProject(ada, unique("Detailed"), true);
  const url = ada.url();
  await ada.getByRole("link", { name: "Members", exact: true }).click();
  await choose(ada, "Person or team", "Ben Okafor");
  await ada.getByRole("button", { name: "Add to project" }).click();
  await expect(ada.getByRole("row", { name: /Ben Okafor/ })).toContainText("Contributor");
  await ada.getByRole("link", { name: "Setup", exact: true }).click();
  await ada.getByLabel("New label").fill("Print");
  await ada.getByRole("button", { name: "Add label" }).click();
  await expect(ada.getByRole("list", { name: "Labels" })).toContainText("Print");

  await ada.goto(url);
  await ben.goto(url);
  await addTask(ada, "Brochure");
  await row(ada, "Brochure").click();
  await row(ben, "Brochure").click();
  await expect(ben.getByText("You can read this task but not change it.")).toBeVisible();
  await ada.getByRole("button", { name: /Contributors/ }).click();
  await take(ada.getByRole("option", { name: "Ben Okafor" }));
  await ada.keyboard.press("Escape");
  // Now it is Ben's to change too, apart from whose it is and when it is due
  await expect(ben.getByText("You can read this task but not change it.")).toHaveCount(0);
  await expect(ben.getByLabel("Due")).toBeDisabled();
  await ben.getByRole("button", { name: /Labels/ }).click();
  await take(ben.getByRole("option", { name: "Print" }));
  await ben.keyboard.press("Escape");
  await expect(row(ada, "Brochure")).toContainText("Print");
  await ben.getByLabel("Estimate").fill("soon");
  await ben.getByLabel("Estimate").press("Enter");
  await expect(ben.getByText("Write hours and minutes")).toBeVisible();
  await ben.getByLabel("Estimate").fill("1.5");
  await ben.getByLabel("Estimate").press("Enter");
  await expect(ada.getByLabel("Estimate")).toHaveValue("1h 30m");

  for (const name of ["Text", "Pictures"]) {
    await ben.getByLabel("New subtask title").fill(name);
    await ben.getByLabel("New subtask title").press("Enter");
    await expect(ben.getByLabel("New subtask title")).toHaveValue("");
  }
  await expect(row(ada, "Brochure")).toContainText("0 of 2 done");
  await panel(ben).getByRole("button", { name: "Text" }).click();
  await pick(ben, /Status/, "Done");
  await expect(row(ada, "Brochure")).toContainText("1 of 2 done");
  await expect(ben.getByText("Part of").first()).toBeVisible();

  await ada.getByRole("tab", { name: "History" }).click();
  const history = ada.getByRole("list", { name: "History" });
  await expect(history).toContainText("Contributors: nothing");
  await expect(history).toContainText("became Ben Okafor");
  await expect(history).toContainText("became 1h 30m");
  await expect(history).toContainText("became Print");
});
