/** What the axe rules cannot see, on every screen: at 400% zoom, by keyboard, and in stillness. */
import type { Page } from "@playwright/test";
import { ADA, open } from "./people.ts";
import { expect, test } from "./test.ts";

const inProject = [
  "",
  "?show=board",
  "?show=gantt",
  "?show=calendar",
  "/overview",
  "/setup",
  "/files",
  "/activity",
  "/client",
  "/budget",
  "/trash",
  "/members",
];
const inFirm = [
  "",
  "/dashboard",
  "/dashboard?see=administrators",
  "/projects",
  "/search?q=site",
  "/notifications",
  "/notifications/settings",
  "/clients",
  "/time",
  "/approvals",
  "/billing",
  "/rates",
  "/teams",
  "/new-project",
  "/templates",
  "/import",
  "/people",
  "/settings",
  "/ai",
  "/api-keys",
  "/plan",
  "/audit",
];
const outside = ["/account", "/organizations", "/api", "/docs", "/docs/tasks", "/start"];

async function everyAddress(page: Page): Promise<string[]> {
  const [, org, project] = /(\/o\/[^/]+)(\/p\/[^/?]+)/.exec(page.url()) as RegExpExecArray;
  return [
    ...inProject.map((p) => `${org}${project}${p}`),
    ...inFirm.map((p) => `${org}${p}`),
    ...outside,
  ];
}

/** Until what it shows has stopped changing. */
async function settled(page: Page, address: string) {
  await page.goto(address);
  await expect(page.locator("h1").first()).toBeVisible();
  await page.waitForLoadState("networkidle").catch(() => undefined);
}

const short = (address: string) => address.replace(/[0-9a-f-]{36}/g, "…");

test("nothing is cut off at 400% zoom, nor with more air between letters", async ({ browser }) => {
  test.setTimeout(150_000);
  const page = await open(browser, ADA);
  const all = await everyAddress(page);
  await page.setViewportSize({ width: 320, height: 640 });
  const wrong: string[] = [];
  for (const address of all) {
    await settled(page, address);
    for (const air of [false, true]) {
      if (air) {
        await page.addStyleTag({
          content: `* { line-height: 1.5 !important; letter-spacing: 0.12em !important;
            word-spacing: 0.16em !important; } p { margin-bottom: 2em !important; }`,
        });
      }
      const found = await page.evaluate(() => {
        const seen: string[] = [];
        const name = (e: Element) =>
          `${e.tagName.toLowerCase()}.${e.getAttribute("class") ?? ""} "${e.textContent?.trim().slice(0, 40)}"`;
        const wide = document.documentElement.scrollWidth;
        if (wide > innerWidth) {
          const last = [...document.querySelectorAll("body *")].filter(
            (e) => e.getBoundingClientRect().right > innerWidth + 1,
          );
          seen.push(`page is ${wide} wide: ${last.slice(-2).map(name).join(", ")}`);
        }
        for (const e of document.querySelectorAll("button, a, label, h1, h2, h3, p, legend")) {
          const s = getComputedStyle(e);
          const cut = s.overflowX !== "visible" && s.textOverflow !== "ellipsis";
          if (cut && e.clientWidth > 1 && e.scrollWidth > e.clientWidth + 1)
            seen.push(`cut: ${name(e)}`);
        }
        // A cell too narrow for its words writes them one letter under the other
        for (const e of document.querySelectorAll("main :is(td, th)")) {
          const { width, height } = e.getBoundingClientRect();
          const box = getComputedStyle(e);
          const room =
            width - Number.parseFloat(box.paddingLeft) - Number.parseFloat(box.paddingRight);
          const says = e.textContent?.trim() ?? "";
          if (width > 1 && says.length > 3 && room < 24 && height > 60)
            seen.push(`squeezed: ${name(e)}`);
        }
        return seen;
      });
      wrong.push(...found.map((f) => `${short(address)}${air ? " (more air)" : ""}: ${f}`));
    }
  }
  expect(wrong).toEqual([]);
});

/** Presses Tab through a screen and says what is wrong with each stop. */
async function walk(page: Page): Promise<string[]> {
  const wrong = new Set<string>();
  let stops = 0;
  for (let i = 0; i < 90; i++) {
    await page.keyboard.press("Tab");
    const stop = await page.evaluate(() => {
      const e = document.activeElement as HTMLElement | null;
      if (!e || e === document.body) return null;
      // The element itself, because its place in the page changes while results come in
      const kept = window as typeof window & { been?: Set<Element> };
      kept.been ??= new Set();
      if (kept.been.has(e)) return { again: true, what: "", bad: [] };
      kept.been.add(e);
      const box = e.getBoundingClientRect();
      const label = e.getAttribute("aria-label") ?? e.textContent?.trim().slice(0, 40) ?? "";
      const what = `${e.tagName.toLowerCase()}.${e.getAttribute("class") ?? ""} "${label}"`;
      const bad: string[] = [];
      // A checkbox and the like are drawn by the label around them
      const hidden = box.width < 3 || getComputedStyle(e).opacity === "0";
      const byLabel = hidden || e.matches("label input:is([type=checkbox], [type=radio])");
      const drawn = byLabel ? e.closest("label") : e;
      const at = drawn?.getBoundingClientRect() ?? box;
      if (!drawn || at.width < 3 || at.height < 3) bad.push("cannot be seen");
      else {
        const [x, y] = [at.left + Math.min(at.width / 2, 40), at.top + Math.min(at.height / 2, 12)];
        if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) bad.push("is outside the window");
        else {
          const top = document.elementFromPoint(x, y);
          if (top && !drawn.contains(top) && !top.contains(drawn)) {
            bad.push(`is under ${top.tagName.toLowerCase()}.${top.getAttribute("class") ?? ""}`);
          }
        }
        const marks = (n: Element | null) => {
          if (!n) return false;
          return [undefined, "::after", "::before"].some((p) => {
            const s = getComputedStyle(n, p);
            return s.outlineStyle !== "none" && s.outlineWidth !== "0px";
          });
        };
        const near = [drawn, ...drawn.querySelectorAll("*"), drawn.parentElement];
        if (!near.some(marks)) bad.push("does not show the focus");
      }
      return { again: false, what, bad };
    });
    // The end. A page that puts the cursor somewhere began in its middle, so on from the top
    if (!stop) continue;
    // Around once
    if (stop.again) break;
    stops += 1;
    for (const b of stop.bad) wrong.add(`${stop.what} ${b}`);
  }
  if (stops < 3) wrong.add(`only ${stops} stops`);
  return [...wrong];
}

for (const half of [0, 1]) {
  test(`every stop of the Tab key can be seen, part ${half + 1}`, async ({ browser }) => {
    test.setTimeout(150_000);
    const page = await open(browser, ADA, { viewport: { width: 1280, height: 800 } });
    const all = (await everyAddress(page)).filter((_, i) => i % 2 === half);
    const wrong: string[] = [];
    for (const address of all) {
      await settled(page, address);
      wrong.push(...(await walk(page)).map((w) => `${short(address)}: ${w}`));
    }
    expect(wrong).toEqual([]);
  });
}

test("each screen says what it is, and moves nothing for those who ask for stillness", async ({
  browser,
}) => {
  test.setTimeout(150_000);
  const page = await open(browser, ADA, { reducedMotion: "reduce" });
  const wrong: string[] = [];
  const titles = new Map<string, string>();
  for (const address of await everyAddress(page)) {
    await page.goto(address);
    await expect(page.locator("h1").first()).toBeVisible();
    const found = await page.evaluate(() => {
      const seen: string[] = [];
      const moving = document.getAnimations().filter((a) => {
        // A fade is no movement
        const fades = ["opacity", "background-color"];
        if (a instanceof CSSTransition && fades.includes(a.transitionProperty)) return false;
        const t = a.effect?.getComputedTiming();
        return a.playState === "running" && Number(t?.duration ?? 0) > 10;
      });
      if (moving.length > 0) seen.push(`${moving.length} things move`);
      const h1 = document.querySelectorAll("h1").length;
      if (h1 !== 1) seen.push(`${h1} main headings`);
      if (document.querySelectorAll("main").length !== 1) seen.push("not one main part");
      let level = 1;
      for (const h of document.querySelectorAll("h1, h2, h3, h4")) {
        const now = Number(h.tagName[1]);
        if (now > level + 1) seen.push(`heading "${h.textContent}" skips a level`);
        level = now;
      }
      return seen;
    });
    wrong.push(...found.map((f) => `${short(address)}: ${f}`));
    const title = await page.title();
    const view = short(address).replace(/\?.*/, "");
    const other = titles.get(title);
    if (other && other !== view) wrong.push(`${view} and ${other} are both called "${title}"`);
    titles.set(title, view);
  }
  expect(wrong).toEqual([]);
});
