import { type ChildProcess, execSync, spawn } from "node:child_process";
import type { Browser, Page } from "@playwright/test";
import { sql } from "./database.ts";
import { address, createOrganization, createProject, signUp, visitor } from "./people.ts";
import { expect, test } from "./test.ts";
import { inTime } from "./timing.ts";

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
/** The limit is 1.5 seconds. The hosted machine also runs the server and the database on the same
 * few processors, which slowing the browser does not account for, so there it is a fifth more. */
const LIMIT = process.env.CI ? 1_800 : 1_500;

/** How long `work` takes on a processor a quarter as fast as a developer's machine. */
const SLOW = 136;
let slower = 1;

/** What a page does most: make elements, lay them out, look things up. */
function work(): number {
  const once = () => {
    const from = performance.now();
    const box = document.createElement("div");
    for (let i = 0; i < 4_000; i++) {
      const el = document.createElement("div");
      el.className = `c${i % 50}`;
      el.textContent = `Task ${i}`;
      box.append(el);
    }
    document.body.append(box);
    box.getBoundingClientRect();
    const seen = new Map<string, number>();
    for (let i = 0; i < 400_000; i++) seen.set(`k${i % 9_000}`, i);
    box.remove();
    return performance.now() - from;
  };
  return Array.from({ length: 9 }, once).sort((a, b) => a - b)[4] as number;
}

/** Machines differ, and a hosted one is not as fast from one minute to the next, so it is measured
 * before each round. */
async function measure(browser: Browser) {
  const page = await browser.newPage();
  const took = await page.evaluate(work);
  slower = Math.max(1, SLOW / took);
  console.log(
    `This machine takes ${took.toFixed(0)} ms, so it is slowed ${slower.toFixed(1)} times`,
  );
  await page.close();
}

async function slowed(page: Page) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: slower });
}
const at95 = (times: number[]) =>
  times.toSorted((a, b) => a - b)[Math.ceil(times.length * 0.95) - 1] as number;

test("a project with 1,000 tasks is usable within 1.5 seconds", async ({ browser }) => {
  test.setTimeout(600_000);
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
  // Left open, it would redraw its 1,000 tasks after each card that is moved below
  await owner.context().close();

  await inTime("first card moved", LIMIT, async () => {
    await measure(browser);
    const seen: number[] = [];
    const moved: number[] = [];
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
      seen.push(await since());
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
      moved.push(await since());
      await expect(page.getByText("The card went back")).toHaveCount(0);
      await context.close();
    }
    const say = (t: number[]) =>
      `95% within ${at95(t).toFixed(0)} ms, slowest ${Math.max(...t).toFixed(0)} ms`;
    console.log(`1,000 tasks, a slow processor: cards ${say(seen)}`);
    console.log(`1,000 tasks, a slow processor: first card moved ${say(moved)}`);
    return at95(moved);
  });

  // The list: opened, a task opened, and closed again
  await inTime("the list", LIMIT, async () => {
    await measure(browser);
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
    const slowest = Math.max(...steps);
    console.log(`1,000 tasks, a slow processor: list, slowest step ${slowest.toFixed(0)} ms`);
    return slowest;
  });
});

test("a plan of 2,000 tasks recalculates within half a second and scrolls smoothly", async ({
  browser,
}) => {
  test.setTimeout(120_000);
  const page = await visitor(browser, { viewport: { width: 1500, height: 900 } });
  await signUp(page, address("plan-size"), "Plan Person");
  const org = await createOrganization(page, "Plan size");
  await createProject(page, "A big plan");
  const project = new URL(page.url()).pathname.split("/")[4];
  // 40 strands of 50 tasks, each a day after the one before
  sql(`INSERT INTO work.task (org_id, project_id, number, title, status_id, priority, start_on,
         due_on, work_days, rank, created_by)
       SELECT p.org_id, p.id, n, 'Task ' || n || ' of the plan',
         (SELECT id FROM work.workflow_status s WHERE s.project_id = p.id
           ORDER BY position LIMIT 1),
         2, d, d, 1, 'h' || lpad(n::text, 6, '0') || '1', p.created_by
       FROM work.project p, generate_series(1, 2000) n,
         LATERAL (SELECT date '2027-03-01' + (n - 1) % 50 % 5 + 7 * ((n - 1) % 50 / 5) AS d) x
       WHERE p.id = '${project}'`);
  sql(`UPDATE work.project SET next_task_number = 2001 WHERE id = '${project}'`);
  sql(`INSERT INTO work.dependency (org_id, project_id, before_id, after_id, kind, lag_days,
         created_by)
       SELECT a.org_id, a.project_id, a.id, b.id, 'FS', 0, a.created_by FROM work.task a
       JOIN work.task b ON b.project_id = a.project_id AND b.number = a.number + 1
       WHERE a.project_id = '${project}' AND a.number % 50 <> 0`);
  await page.goto(`${BUILT}/o/${org}/p/${project}?show=gantt`);
  const plan = page.getByRole("grid", { name: "Plan" });
  const first = plan.getByRole("button", { name: /-1: / });
  await first.waitFor();

  // Each day further pushes the 49 tasks after it
  const times: number[] = [];
  const trying = page.getByRole("region", { name: "New dates" });
  for (let i = 0; i < 10; i++) {
    const box = await first.boundingBox();
    if (!box) throw new Error("not on screen");
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * 1.5, box.y + box.height / 2, { steps: 3 });
    const [reply] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/schedule:preview")),
      page.mouse.up(),
    ]);
    await reply.finished();
    times.push(reply.request().timing().responseEnd);
    await expect(trying.getByText("49 more tasks move.")).toBeVisible();
  }
  await trying.getByRole("button", { name: "Cancel" }).click();

  await measure(browser);
  await slowed(page);
  await page.mouse.move(700, 600);
  const frames = page.evaluate(
    () =>
      new Promise<number[]>((done) => {
        const gaps: number[] = [];
        const start = performance.now();
        let last = start;
        const tick = (t: number) => {
          gaps.push(t - last);
          last = t;
          if (t - start < 3_000) requestAnimationFrame(tick);
          else done(gaps.slice(1));
        };
        requestAnimationFrame(tick);
      }),
  );
  for (let i = 0; i < 80; i++) {
    await page.mouse.wheel(0, 150);
    await page.waitForTimeout(16);
  }
  const gaps = await frames;
  expect(await page.evaluate(() => scrollY)).toBeGreaterThan(3_000);
  console.log(
    `2,000 tasks in a plan: recalculated within ${at95(times).toFixed(0)} ms; scrolling, a slow processor: 95% of frames within ${at95(gaps).toFixed(0)} ms, longest ${Math.max(...gaps).toFixed(0)} ms`,
  );
  expect(at95(times)).toBeLessThan(500);
  expect(at95(gaps)).toBeLessThan(50);
  expect(Math.max(...gaps)).toBeLessThan(200);
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/plan-size.png` });
});
