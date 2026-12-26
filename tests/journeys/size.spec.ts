import { type ChildProcess, execSync, spawn } from "node:child_process";
import { expect, type Page, test } from "@playwright/test";
import { sql } from "./database.ts";
import { address, createOrganization, createProject, signUp, visitor } from "./people.ts";

/** The built app, as people get it. The rest of the journeys use the development server. */
const BUILT = "http://localhost:55174";
let served: ChildProcess;
test.beforeAll(async () => {
  test.setTimeout(90_000);
  execSync("pnpm --filter web build", { stdio: "pipe" });
  served = spawn("pnpm", ["--filter", "web", "exec", "vite", "preview"], { detached: true });
  await expect(async () => expect((await fetch(BUILT)).ok).toBe(true)).toPass({ timeout: 20_000 });
});
test.afterAll(() => {
  if (served?.pid) process.kill(-served.pid);
});

const TASKS = 1_000;
const RUNS = 20;

/** A quarter of a developer's machine. The pipeline's machines are about half as fast already. */
const SLOWER = process.env.CI ? 2 : 4;

async function slowed(page: Page) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: SLOWER });
}
const at95 = (times: number[]) =>
  times.toSorted((a, b) => a - b)[Math.ceil(times.length * 0.95) - 1] as number;

test("a project with 1,000 tasks is usable within 1.5 seconds", async ({ browser }) => {
  test.setTimeout(180_000);
  const owner = await visitor(browser);
  await signUp(owner, address("size"), "Size Person");
  const org = await createOrganization(owner, "Size");
  await createProject(owner, "A big project");
  const project = new URL(owner.url()).pathname.split("/")[4];
  sql(`INSERT INTO work.task (org_id, project_id, number, title, status_id, priority, owner_id,
         due_on, rank, created_by)
       SELECT p.org_id, p.id, n, 'Task ' || n || CASE WHEN n % 3 = 0
           THEN ' with a longer title that goes on to a second line of the card' ELSE '' END,
         (SELECT id FROM work.workflow_status s WHERE s.project_id = p.id
           ORDER BY position OFFSET n % 5 LIMIT 1),
         n % 4, CASE WHEN n % 2 = 0 THEN p.created_by END, current_date + n % 60 - 20,
         'h' || lpad(n::text, 6, '0') || '1', p.created_by
       FROM work.project p, generate_series(1, ${TASKS}) n WHERE p.id = '${project}'`);
  sql(`UPDATE work.project SET next_task_number = ${TASKS + 1} WHERE id = '${project}'`);
  const storageState = await owner.context().storageState();

  const [seen, moved]: number[][] = [[], []];
  for (let i = 0; i < RUNS; i++) {
    // Nothing kept from the time before, except being signed in
    const context = await browser.newContext({
      storageState,
      viewport: { width: 1700, height: 900 },
    });
    const page = await context.newPage();
    await slowed(page);
    await page.goto(`${BUILT}/o/${org}/p/${project}?show=board`, { waitUntil: "commit" });
    const since = () => page.evaluate(() => performance.now());
    const from = page.getByRole("grid", { name: "Backlog" }).getByRole("row").first();
    await from.waitFor();
    seen?.push(await since());
    const title = (await from.getAttribute("aria-label")) ?? "";
    const [a, b] = [
      await from.boundingBox(),
      await page.getByRole("grid", { name: "Ready" }).boundingBox(),
    ];
    if (!a || !b) throw new Error("not on screen");
    await page.mouse.move(a.x + 60, a.y + 40);
    await page.mouse.down();
    await page.mouse.move(b.x + 60, b.y + 60, { steps: 4 });
    await page.mouse.up();
    await page.getByRole("grid", { name: "Ready" }).getByRole("row", { name: title }).waitFor();
    moved?.push(await since());
    await expect(page.getByText("The card went back")).toHaveCount(0);
    await context.close();
  }
  // The list: opened, a task opened, and closed again
  const steps: number[] = [];
  for (let i = 0; i < 5; i++) {
    const context = await browser.newContext({ storageState });
    const page = await context.newPage();
    await slowed(page);
    await page.goto(`${BUILT}/o/${org}/p/${project}`, { waitUntil: "commit" });
    const now = () => page.evaluate(() => performance.now());
    // Whichever is first: the cards moved above are now at the top
    const task = page.locator(".tasks [data-key] .title").first();
    await task.waitFor();
    steps.push(await now());
    let before = await now();
    await task.click();
    await page.getByRole("textbox", { name: "Title", exact: true }).waitFor();
    steps.push((await now()) - before);
    before = await now();
    await page.keyboard.press("Escape");
    await page.locator(".panel").waitFor({ state: "detached" });
    steps.push((await now()) - before);
    await context.close();
  }
  console.log(
    `1,000 tasks, processor slowed ${SLOWER} times: list, slowest step ${Math.max(...steps).toFixed(0)} ms`,
  );
  const say = (t: number[]) =>
    `95% within ${at95(t).toFixed(0)} ms, slowest ${Math.max(...t).toFixed(0)} ms`;
  console.log(`1,000 tasks, processor slowed ${SLOWER} times: cards ${say(seen ?? [])}`);
  console.log(
    `1,000 tasks, processor slowed ${SLOWER} times: first card moved ${say(moved ?? [])}`,
  );
  expect(at95(moved ?? [])).toBeLessThan(1_500);
  expect(Math.max(...steps)).toBeLessThan(1_500);
});
