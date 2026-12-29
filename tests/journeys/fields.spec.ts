/** TSK-6: fields that a project adds to its tasks. */
import type { Page } from "@playwright/test";
import { addTask, addToProject, choose, pick, row, together, unique } from "./people.ts";
import { expect, test } from "./test.ts";

const box = (page: Page, name: string) => page.getByRole("textbox", { name, exact: true });
const fields = (page: Page) => page.getByRole("list", { name: "Fields" });

async function add(page: Page, name: string, kind: string): Promise<void> {
  await page.getByLabel("New field").fill(name);
  await pick(page, "Holds", kind);
  if (kind === "Money") await choose(page, "Currency", "EUR Euro");
  if (kind === "Choice") await page.getByLabel("Choices").fill("Draft\nFinal");
  await page.getByRole("button", { name: "Add field" }).click();
  await expect(fields(page).getByText(name, { exact: true })).toBeVisible();
}

test("a project asks its own questions about its tasks", async ({ browser }) => {
  test.slow();
  const { owner, member } = await together(browser);
  await addToProject(owner, "Member Person");
  await owner.getByRole("link", { name: "Setup" }).click();
  await add(owner, "Fee", "Money");
  await add(owner, "Phase", "Choice");
  await add(owner, "Brief", "Link");
  await add(owner, "Pages", "Number");
  await owner.getByRole("link", { name: "Tasks", exact: true }).click();
  const title = unique("Priced");
  await expect(member.getByLabel("New task title")).toBeVisible();
  await addTask(member, title);
  for (const page of [owner, member]) await row(page, title).click();

  // What cannot be read stays, with the reason
  await box(owner, "Fee").fill("lots");
  await box(owner, "Fee").press("Enter");
  await expect(owner.getByText(/^Write an amount, like/)).toBeVisible();
  await box(owner, "Fee").fill("1250.5");
  await box(owner, "Fee").press("Enter");
  await expect(box(owner, "Fee")).toHaveValue("1,250.50");
  await expect(box(member, "Fee")).toHaveValue("1,250.50");
  await box(owner, "Brief").fill("example.test/brief");
  await box(owner, "Brief").press("Enter");
  await expect(member.getByRole("link", { name: /^Open brief/ })).toHaveAttribute(
    "href",
    "https://example.test/brief",
  );

  // Two people fill in different fields at once: both stand
  await box(owner, "Pages").fill("12");
  await pick(member, "Phase", "Final");
  await expect(owner.getByRole("button", { name: /Phase/ })).toContainText("Final");
  await box(owner, "Pages").press("Enter");
  await expect(box(member, "Pages")).toHaveValue("12");
  await expect(owner.getByText("Someone changed this first.")).toHaveCount(0);

  // The same one: the second chooses
  await box(owner, "Pages").fill("20");
  await box(member, "Pages").fill("30");
  // Saved for certain before the owner saves. The mark beside the row can be of the change before
  const saved = member.waitForResponse((r) => r.request().method() === "PATCH" && r.ok());
  await box(member, "Pages").press("Enter");
  await saved;
  await expect(row(owner, title).locator(".revision")).toBeVisible();
  await box(owner, "Pages").press("Enter");
  const notice = owner.getByRole("alert").filter({ hasText: "Someone changed this first." });
  await expect(notice).toContainText("Pages now30Yours20");
  await notice.getByRole("button", { name: "Use mine" }).click();
  await expect(box(member, "Pages")).toHaveValue("20");
  await owner.getByRole("tab", { name: "History" }).click();
  const past = owner.getByRole("list", { name: "History" });
  await expect(past).toContainText("Pages: 30 → became 20");
  await expect(past).toContainText("Pages: 12 → became 30");
  await expect(past).toContainText("Fee: nothing → became €1,250.50");

  // A choice goes, from the task too, and the history keeps it
  await owner.getByRole("link", { name: "Setup" }).click();
  await owner.getByRole("button", { name: "Edit Phase" }).click();
  await owner.getByRole("textbox", { name: "Choice 1" }).fill("Outline");
  await owner.getByRole("button", { name: "Remove choice 2" }).click();
  await expect(owner.getByText("Final will come off every task that has it.")).toBeVisible();
  await owner.getByRole("button", { name: "Save" }).click();
  await expect(fields(owner)).toContainText("Outline");
  await expect(member.getByRole("button", { name: /Phase/ })).toContainText("None");
  await member.getByRole("tab", { name: "History" }).click();
  await expect(member.getByRole("list", { name: "History" })).toContainText(
    "Phase: Final → became nothing",
  );
  await owner.getByRole("button", { name: "Remove Fee" }).click();
  await owner.getByRole("button", { name: "Remove field" }).click();
  await expect(fields(owner).getByText("Fee", { exact: true })).toHaveCount(0);
  await member.getByRole("tab", { name: "Details" }).click();
  await expect(box(member, "Fee")).toHaveCount(0);
});
