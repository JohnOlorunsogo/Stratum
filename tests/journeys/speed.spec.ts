import { expect, test } from "@playwright/test";
import { ADA, BEN, open, row, unique } from "./people.ts";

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
