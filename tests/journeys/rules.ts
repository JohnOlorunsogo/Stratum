import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** The accessibility rules, for what is on screen now. */
export async function noProblems(page: Page, where: string) {
  // Let entrance motion finish: half-faded text would fail the contrast rule
  await page.waitForFunction(() =>
    document.getAnimations().every((a) => a.playState !== "running"),
  );
  // Gradients make axe mark text as undecided; flatten the canvas glow while axe runs
  const style = await page.addStyleTag({ content: ":root { --daylight: none !important; }" });
  let results: Awaited<ReturnType<AxeBuilder["analyze"]>>;
  try {
    results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
  } finally {
    await style.evaluate((el) => el.parentNode?.removeChild(el)).catch(() => undefined);
  }
  const found = results.violations.map(
    (v) => `${v.id}: ${v.nodes.map((n) => `${n.target} ${n.html.slice(0, 200)}`).join(", ")}`,
  );
  for (const item of results.incomplete) {
    if (item.id !== "color-contrast") continue;
    const gradientNodes = item.nodes.filter((n) =>
      [...n.any, ...n.all, ...n.none].some(
        (c) => (c.data as { messageKey?: unknown } | undefined)?.messageKey === "bgGradient",
      ),
    );
    if (gradientNodes.length > 0) {
      found.push(
        `color-contrast (bgGradient): ${gradientNodes
          .map((n) => `${n.target} ${n.html.slice(0, 200)}`)
          .join(", ")}`,
      );
    }
  }
  expect(found, where).toEqual([]);
}
