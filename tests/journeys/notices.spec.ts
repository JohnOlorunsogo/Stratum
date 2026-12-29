/** NTF-2 and 3: notifications in the app and by email, and choosing between them. */
import type { Page } from "@playwright/test";
import { sql } from "./database.ts";
import { ADA, addTask, addToProject, BEN, letter, open, pick, row, together } from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const rail = (page: Page) => page.getByRole("navigation", { name: "Work", exact: true });
const news = (page: Page) =>
  page.getByRole("list", { name: "Notifications", exact: true }).locator(":scope > li");

/** From the open project. */
async function give(page: Page, title: string, to: string) {
  await addTask(page, title);
  await row(page, title).click();
  await pick(page, "Owner", to);
  await page.getByRole("button", { name: "Close", exact: true }).click();
}

test("being given work: counted at once, opened, and then read", async ({ browser }) => {
  const { owner, member, org, email } = await together(browser);
  await addToProject(owner, "Member Person");
  await give(owner, "Poster", "Member Person");
  await give(owner, "Banner", "Member Person");
  await expect(rail(member).getByRole("link", { name: "Notifications (1 new)" })).toBeVisible();
  await rail(member)
    .getByRole("link", { name: /^Notifications/ })
    .click();
  await expect(news(member)).toHaveCount(1);
  await expect(news(member)).toContainText("Owner Person gave you 2 tasks");
  await noProblems(member, "notifications");
  await member.getByRole("link", { name: /Banner/ }).click();
  await expect(member.getByRole("textbox", { name: "Title", exact: true })).toHaveValue("Banner");
  await expect(
    rail(member).getByRole("link", { name: "Notifications", exact: true }),
  ).toBeVisible();
  // Nobody hears of what they did themself
  await expect(rail(owner).getByRole("link", { name: "Notifications", exact: true })).toBeVisible();

  // What is still unread after five minutes comes by email
  await give(owner, "Leaflet", "Member Person");
  await expect(rail(member).getByRole("link", { name: "Notifications (1 new)" })).toBeVisible();
  sql(`UPDATE notification.notice SET email_at = now() WHERE org_id = '${org}'
       AND email_at IS NOT NULL`);
  await member.goto(await letter(email, "gave you"));
  await expect(member.getByRole("textbox", { name: "Title", exact: true })).toHaveValue("Leaflet");
  // Coming from the email counts as reading it
  await expect(
    rail(member).getByRole("link", { name: "Notifications", exact: true }),
  ).toBeVisible();
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`choosing what to hear of and when, ${colorScheme}`, async ({ browser }) => {
    const email = colorScheme === "light" ? ADA : BEN;
    const page = await open(browser, email, { colorScheme });
    await rail(page)
      .getByRole("link", { name: /^Notifications/ })
      .click();
    await page.getByRole("link", { name: "Notification settings" }).click();
    await expect(page.getByRole("heading", { name: "Notification settings" })).toBeVisible();
    const all = page.getByRole("region", { name: "What you hear of" });
    const box = all.getByRole("checkbox", { name: "Email: Someone comments on your work" });
    const was = await box.isChecked();
    await box.focus();
    await page.keyboard.press("Space");
    await expect(box).toBeChecked({ checked: !was });
    await expect(box).toBeEnabled();
    // A phone is a way of its own
    const phone = all.getByRole("checkbox", { name: "Phone: Someone comments on your work" });
    const buzzed = await phone.isChecked();
    await phone.press("Space");
    await expect(phone).toBeChecked({ checked: !buzzed });
    await expect(phone).toBeEnabled();
    await expect(box).toBeChecked({ checked: !was });
    const daily = page.getByRole("checkbox", { name: "One email a day" });
    if (!(await daily.isChecked())) await daily.press("Space");
    await page.getByLabel("Send it at").fill(was ? "07:30" : "16:45");
    await noProblems(page, "notification settings");
    // The button is off while it saves too, and a reload then would stop it
    const saved = page.waitForResponse((r) => r.request().method() === "PATCH" && r.ok());
    await page.getByRole("button", { name: "Save times" }).click();
    await saved;
    await expect(page.getByRole("button", { name: "Save times" })).toBeDisabled();
    await page.reload();
    await expect(page.getByLabel("Send it at")).toHaveValue(was ? "07:30" : "16:45");
    await expect(box).toBeChecked({ checked: !was });

    // For one project
    const own = page.getByRole("region", { name: "Harbor website" });
    if (await own.isVisible()) {
      await own.getByRole("button", { name: /Same as all/ }).click();
      await expect(own).toHaveCount(0);
    }
    const find = page.getByRole("combobox", { name: "Choose for a project" });
    await find.click();
    await find.pressSequentially("Harbor web");
    await page
      .getByRole("option", { name: /Harbor website/ })
      .first()
      .click();
    await own
      .getByRole("checkbox", { name: "In the app: Someone gives you a task" })
      .press("Space");
    await expect(
      own.getByRole("checkbox", { name: "In the app: Someone gives you a task" }),
    ).not.toBeChecked();
    await noProblems(page, "a project that differs");
    await page.setViewportSize({ width: 375, height: 812 });
    await noProblems(page, "notification settings on a phone");
    expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(375);
    await own.getByRole("button", { name: /Same as all/ }).click();
    await expect(own).toHaveCount(0);
  });
}
