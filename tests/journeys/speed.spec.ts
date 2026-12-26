import { expect, test } from "@playwright/test";
import { ADA, addTask, addToProject, BEN, open, pick, row, together, unique } from "./people.ts";

test("a task created in one browser appears in another within a second", async ({ browser }) => {
  const [ada, ben] = await Promise.all([open(browser, ADA), open(browser, BEN)]);
  const times: number[] = [];
  for (let i = 0; i < 10; i++) {
    const title = unique("Shared");
    await ada.getByLabel("New task title").fill(title);
    const seen = ben.getByText(title, { exact: true }).waitFor({ timeout: 5_000 });
    const start = performance.now();
    await ada.getByRole("button", { name: "Add task" }).click();
    await seen;
    times.push(performance.now() - start);
    await expect(row(ben, title).getByText("Ada Lindqvist").first()).toBeVisible();
  }
  times.sort((a, b) => a - b);
  test
    .info()
    .annotations.push({ type: "slowest of 10", description: `${times.at(-1)?.toFixed(0)} ms` });
  console.log(
    `click to visible elsewhere: median ${times[5]?.toFixed(0)} ms, slowest ${times[9]?.toFixed(0)} ms`,
  );
  expect(times.at(-1)).toBeLessThan(1_000);
});

test("a task given to someone appears on their My Work within a second", async ({ browser }) => {
  const { owner: ada, member: ben } = await together(browser);
  await addToProject(ada, "Member Person");
  await ben.getByRole("link", { name: "My Work" }).click();
  await expect(ben.getByText("Live", { exact: true })).toBeVisible();
  const times: number[] = [];
  for (let i = 0; i < 5; i++) {
    const title = unique("Given");
    await addTask(ada, title);
    await row(ada, title).click();
    const seen = ben.getByText(title, { exact: true }).waitFor({ timeout: 5_000 });
    await pick(ada, /Owner/, "Member Person");
    const start = performance.now();
    await seen;
    times.push(performance.now() - start);
    // Off the list again, so it stays short enough to show everything
    await pick(ada, /Status/, "Done");
    await ada.getByRole("button", { name: "Close" }).click();
  }
  console.log(`given to on My Work: slowest ${Math.max(...times).toFixed(0)} ms`);
  expect(Math.max(...times)).toBeLessThan(1_000);
});
