import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** The accessibility rules, for what is on screen now. */
export async function noProblems(page: Page, where: string) {
  // Let entrance motion finish: half-faded text would fail the contrast rule
  await page.waitForFunction(() =>
    document.getAnimations().every((a) => a.playState !== "running"),
  );
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const found = violations.map(
    (v) => `${v.id}: ${v.nodes.map((n) => `${n.target} ${n.html.slice(0, 200)}`).join(", ")}`,
  );
  expect(found, where).toEqual([]);
}
