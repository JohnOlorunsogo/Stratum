/** The menu beside every page: the light and dark button, and names longer than it is wide. */
import type { Page } from "@playwright/test";
import {
  ADA,
  address,
  createOrganization,
  createProject,
  open,
  signUp,
  take,
  unique,
  visitor,
} from "./people.ts";
import { expect, test } from "./test.ts";

const canvas = (page: Page) =>
  page.evaluate(() => getComputedStyle(document.body).getPropertyValue("color"));

for (const colorScheme of ["light", "dark"] as const) {
  test(`each press changes the look, on a ${colorScheme} device`, async ({ browser }) => {
    const page = await open(browser, ADA, { colorScheme });
    const other = colorScheme === "light" ? "dark" : "light";
    let ink = await canvas(page);
    for (const to of [other, colorScheme, other]) {
      await page.getByRole("button", { name: `Use ${to} theme` }).click();
      await expect.poll(() => canvas(page)).not.toBe(ink);
      ink = await canvas(page);
    }
    // It stays that way, until the person asks to follow the device again
    await page.reload();
    await expect(page.getByRole("button", { name: `Use ${colorScheme} theme` })).toBeVisible();
    expect(await canvas(page)).toBe(ink);
    await page.getByRole("link", { name: "Ada Lindqvist", exact: true }).click();
    const theme = page.getByRole("region", { name: "Appearance" }).getByRole("button");
    await theme.click();
    await take(page.getByRole("option", { name: "Same as this device" }));
    await expect(page.getByRole("button", { name: `Use ${other} theme` })).toBeVisible();
    await expect.poll(() => canvas(page)).not.toBe(ink);
  });
}

test("a long project name is shortened inside the menu", async ({ browser }) => {
  const page = await visitor(browser);
  await signUp(page, address("long"), "Lena Ong");
  await createOrganization(page, unique("Ong"));
  const name = "Development of a very long website name that no menu could ever hold in one line";
  await createProject(page, name);
  const [menu, place] = [page.locator(".rail"), page.locator(".rail-link", { hasText: name })];
  const [outer, inner] = [await menu.boundingBox(), await place.boundingBox()];
  if (!outer || !inner) throw new Error("The menu is not there");
  expect(inner.x + inner.width).toBeLessThan(outer.x + outer.width);
});
