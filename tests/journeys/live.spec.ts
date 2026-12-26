import { expect, test } from "@playwright/test";
import { ADA, addTask, BEN, CLEO, open, row, titleField, unique } from "./people.ts";

test("edits travel both ways and carry a revision mark", async ({ browser }) => {
  const [ada, ben] = await Promise.all([open(browser, ADA), open(browser, BEN)]);
  const title = unique("Draft");
  await addTask(ben, title);
  await row(ada, title).click();
  const renamed = unique("Final");
  await titleField(ada).fill(renamed);
  await titleField(ada).press("Enter");
  await expect(row(ben, renamed)).toBeVisible();
  await expect(row(ben, renamed).locator(".revision")).toHaveText("Ada Lindqvist");
  // Ada's own edit is not news to her. The mark she sees is for Ben, who created the task.
  await expect(row(ada, renamed).locator(".revision")).toHaveText("Ben Okafor");
});

test("two people editing one title: the second is asked, never overwritten", async ({
  browser,
}) => {
  const [ada, ben] = await Promise.all([open(browser, ADA), open(browser, BEN)]);
  const title = unique("Contested");
  await addTask(ben, title);
  await row(ben, title).click();
  await row(ada, title).click();
  await titleField(ada).fill(`${title} by Ada`);
  // Ben saves while Ada is still typing
  await titleField(ben).fill(`${title} by Ben`);
  await titleField(ben).press("Enter");
  await expect(row(ada, `${title} by Ben`)).toBeVisible();
  await expect(titleField(ada)).toHaveValue(`${title} by Ada`);
  await titleField(ada).press("Enter");
  await expect(ada.getByRole("alert")).toContainText("Someone changed this first");
  await expect(row(ben, `${title} by Ben`)).toBeVisible();
  await ada.getByRole("button", { name: "Use mine" }).click();
  await expect(row(ben, `${title} by Ada`)).toBeVisible();
});

test("changes to different fields both stand", async ({ browser }) => {
  const [ada, ben] = await Promise.all([open(browser, ADA), open(browser, BEN)]);
  const title = unique("Merged");
  await addTask(ben, title);
  await row(ben, title).click();
  await row(ada, title).click();
  await titleField(ada).fill(`${title} renamed`);
  await ben.getByRole("button", { name: /Status/ }).click();
  await ben.getByRole("option", { name: "Done" }).click();
  await expect(row(ada, title)).toContainText("Done");
  await titleField(ada).press("Enter");
  await expect(row(ben, `${title} renamed`)).toContainText("Done");
  await expect(ada.getByRole("alert")).toHaveCount(0);
});

test("a viewer can follow the work but is offered nothing to change", async ({ browser }) => {
  const [ada, cleo] = await Promise.all([open(browser, ADA), open(browser, CLEO)]);
  const title = unique("Read only");
  await addTask(ada, title);
  await expect(cleo.getByLabel("New task title")).toHaveCount(0);
  await row(cleo, title).click();
  await expect(cleo.getByText("You can read this task but not change it.")).toBeVisible();
  await expect(titleField(cleo)).toBeDisabled();
});

test("without live updates the screen says so, still saves, and recovers", async ({ browser }) => {
  const ben = await open(browser, BEN);
  const ada = await (await browser.newContext()).newPage();
  let block = true;
  await ada.routeWebSocket(/\/v1\/realtime/, (ws) => {
    if (block) void ws.close();
    else ws.connectToServer();
  });
  await ada.goto("/sign-in");
  await ada.getByLabel("Email").fill(ADA);
  await ada.getByLabel("Password").fill("local development only");
  await ada.getByRole("button", { name: "Sign in" }).click();
  await expect(ada.getByText("Refreshing every 30 seconds")).toBeVisible();
  const title = unique("Saved offline");
  await addTask(ada, title);
  await expect(row(ben, title)).toBeVisible();
  const missed = unique("While away");
  await addTask(ben, missed);
  block = false;
  await expect(ada.getByText("Live", { exact: true })).toBeVisible({ timeout: 25_000 });
  await expect(row(ada, missed)).toBeVisible();
});
