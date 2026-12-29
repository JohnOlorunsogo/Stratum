/** COL-1, 2, 3 and 5: comments in threads, naming people, who reads them, and what happened. */
import type { Page } from "@playwright/test";
import {
  ADA,
  addTask,
  addToProject,
  BEN,
  CLEO,
  choose,
  createProject,
  open,
  pick,
  row,
  unique,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const write = async (page: Page, label: string, words: string) => {
  const box = page.getByRole("textbox", { name: label, exact: true });
  await expect(box).toBeFocused();
  await box.pressSequentially(words);
};
const thread = (page: Page, words: string) => page.getByRole("article").filter({ hasText: words });

for (const colorScheme of ["light", "dark"] as const) {
  test(`a thread on a task: named, answered, edited and deleted, ${colorScheme}`, async ({
    browser,
  }) => {
    const ada = await open(browser, ADA, { colorScheme });
    const ben = await open(browser, BEN, { colorScheme });
    await createProject(ada, unique("Talked"));
    const url = ada.url();
    await addToProject(ada, "Ben Okafor");
    await addTask(ada, "Poster");
    await row(ada, "Poster").click();
    await ada.getByRole("tab", { name: "Comments" }).click();
    await ada.getByRole("button", { name: "Write a comment" }).click();
    // An address is left as it is, and an @ by itself asks who is meant
    await write(ada, "New comment", "Mail a@b.test and ask @");
    await expect(ada.getByRole("dialog", { name: "Name someone" })).toBeVisible();
    await noProblems(ada, "naming someone");
    await ada.keyboard.type("ben");
    await ada.keyboard.press("Enter");
    await ada.keyboard.type("about it");
    await expect(ada.getByText("Only your team sees this.")).toBeVisible();
    // Nothing is lost by looking elsewhere
    await ada.getByRole("tab", { name: "Details" }).click();
    await ada.getByRole("tab", { name: "Comments" }).click();
    await expect(ada.getByRole("textbox", { name: "New comment" })).toContainText(
      "Mail a@b.test and ask @Ben Okafor about it",
    );
    await noProblems(ada, "writing a comment");
    await ada.getByRole("button", { name: "Comment to the team" }).click();
    await expect(thread(ada, "about it")).toContainText("Team only");

    await ben.goto(url);
    await row(ben, "Poster").click();
    await ben.getByRole("tab", { name: "Comments" }).click();
    await expect(thread(ben, "about it")).toContainText("@Ben Okafor");
    await expect(ben.getByRole("button", { name: "Edit", exact: true })).toHaveCount(0);
    await ben.getByRole("button", { name: "Reply" }).click();
    await write(ben, "Reply", "Asked them");
    await ben.getByRole("button", { name: "Comment to the team" }).click();
    const reply = ada.getByRole("list", { name: "Replies" });
    await expect(reply).toContainText("Asked them");
    await expect(reply).toContainText("Ben Okafor");

    await ben.getByRole("button", { name: "Edit", exact: true }).click();
    await write(ben, "Comment", " twice");
    await ben.getByRole("button", { name: "Save comment" }).click();
    await expect(reply).toContainText("Asked them twice");
    await reply.getByRole("button", { name: "Edited" }).click();
    await expect(ada.getByRole("dialog")).toContainText("Asked them");
    await expect(ada.getByRole("dialog")).not.toContainText("twice");
    await noProblems(ada, "earlier versions");
    await ada.keyboard.press("Escape");
    await ben.getByRole("button", { name: "Reply" }).click();
    await write(ben, "Reply", "They agreed");
    await ben.getByRole("button", { name: "Comment to the team" }).click();
    await expect(reply).toContainText("They agreed");
    // A lead can delete what others wrote, but not change it
    await expect(reply.getByRole("button", { name: "Edit", exact: true })).toHaveCount(0);
    await reply.getByRole("button", { name: "Delete" }).first().click();
    await ada.getByRole("button", { name: "Delete comment" }).click();
    await expect(ben.getByText("Asked them twice")).toHaveCount(0);
    // One that has an answer leaves a mark, so the answer still makes sense
    await ada.getByRole("button", { name: "Delete", exact: true }).first().click();
    await ada.getByRole("button", { name: "Delete comment" }).click();
    await expect(ben.getByText("This comment was deleted.")).toBeVisible();
    await expect(ben.getByText("about it")).toHaveCount(0);
    await expect(ben.getByText("They agreed")).toBeVisible();
  });
}

test("naming someone who is not on the project tells the writer, not them", async ({ browser }) => {
  const ada = await open(browser, ADA);
  await createProject(ada, unique("Quiet"));
  await ada.getByRole("link", { name: "Activity", exact: true }).click();
  await ada.getByRole("button", { name: "Write a comment" }).click();
  await ada.getByRole("button", { name: "Name someone" }).click();
  await ada.keyboard.type("cleo");
  await ada.keyboard.press("Enter");
  await ada.keyboard.type("have a look");
  await ada.getByRole("button", { name: "Comment to the team" }).click();
  await expect(ada.getByText(/Not told: Cleo/)).toBeVisible();
  await noProblems(ada, "not told");

  const cleo = await open(browser, CLEO);
  await cleo.goto(ada.url());
  await expect(cleo.getByRole("heading", { name: "Nothing here" })).toBeVisible();
  await ada.getByRole("button", { name: "Add to project" }).click();
  await expect(ada.getByText(/Not told/)).toHaveCount(0);
  await cleo.reload();
  await expect(thread(cleo, "have a look")).toContainText("Ada Lindqvist");
  // A viewer reads, and has nothing to press that would fail
  await expect(cleo.getByRole("button", { name: "Write a comment" })).toHaveCount(0);
  await expect(cleo.getByRole("button", { name: "Reply" })).toHaveCount(0);
});

test("it is always said when a client reads along", async ({ browser }) => {
  const ada = await open(browser, ADA);
  await ada.getByRole("link", { name: "Clients", exact: true }).click();
  const client = unique("Reader");
  await ada.getByRole("button", { name: "New client" }).click();
  await ada.getByLabel("Name", { exact: true }).fill(client);
  await choose(ada, "Currency", "EUR Euro");
  await ada.getByRole("button", { name: "Add client" }).click();
  await expect(ada.getByText(client).first()).toBeVisible();
  await createProject(ada, unique("Shown"));
  await ada.getByRole("link", { name: "Overview", exact: true }).click();
  await choose(ada, "Client", client);
  await ada.getByRole("button", { name: "Save details" }).click();
  await ada.getByRole("link", { name: "Activity", exact: true }).click();
  await ada.getByRole("button", { name: "Write a comment" }).click();
  await expect(ada.getByText("Only your team sees this.")).toBeVisible();
  await pick(ada, /Who sees it/, "Your team and the client");
  await expect(ada.getByText("The client sees this too.")).toBeVisible();
  await ada.getByRole("textbox", { name: "New comment" }).click();
  await ada.keyboard.type("First sketch is ready");
  await noProblems(ada, "comment to a client");
  await ada.getByRole("button", { name: "Comment to the client" }).click();
  await expect(thread(ada, "First sketch")).toContainText("Client sees this");
  // A reply cannot leave the thread's readers in doubt, or change them
  await thread(ada, "First sketch").getByRole("button", { name: "Reply" }).click();
  await expect(ada.getByText("The client sees this too.")).toBeVisible();
  await expect(ada.getByRole("button", { name: /Who sees it/ })).toHaveCount(0);
});

test("what happened is told by person and by kind", async ({ browser }) => {
  const [ada, ben] = [await open(browser, ADA), await open(browser, BEN)];
  await createProject(ada, unique("Told"));
  const url = ada.url();
  await addToProject(ada, "Ben Okafor");
  await addTask(ada, "Cover");
  await row(ada, "Cover").click();
  await pick(ada, /Status/, "Done");
  await ada.getByRole("link", { name: "Activity", exact: true }).click();
  const told = ada.getByRole("list", { name: "Activity" });
  await expect(told).toContainText("You changed the status of");
  await expect(told).toContainText("You changed who is on the project");
  // Someone else's work arrives while the page is open
  await ben.goto(url);
  await addTask(ben, "Spine");
  await expect(told.getByRole("listitem").first()).toContainText("Ben Okafor added");
  await noProblems(ada, "activity");
  await pick(ada, /^Everyone By|^By/, "Ben Okafor");
  await expect(told.getByRole("listitem")).toHaveCount(1);
  await pick(ada, /About/, "Comments");
  await expect(ada.getByText("Nothing like this yet.")).toBeVisible();
  await pick(ada, /About/, "Tasks");
  await told.getByRole("link", { name: /Spine/ }).click();
  await expect(ada.getByRole("textbox", { name: "Title", exact: true })).toHaveValue("Spine");
});
