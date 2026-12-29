/** CLI-2 to 8 and PRJ-5: a client is invited, sees only what is shared, and decides. */
import type { Browser, Page } from "@playwright/test";
import { sql } from "./database.ts";
import {
  ADA,
  address,
  addTask,
  choose,
  createProject,
  finishWithPasskey,
  letter,
  open,
  passkeyDevice,
  row,
  take,
  titleField,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

/** Until the virus check is through. */
const READY = { timeout: 20_000 };
const shots = process.env.SHOTS;
const shot = async (page: Page, name: string) => {
  if (shots) await page.screenshot({ path: `${shots}/${name}.png` });
};

const tab = (page: Page, name: string) =>
  page
    .getByRole("navigation", { name: "Project", exact: true })
    .getByRole("link", { name, exact: true });

/** A project for a client of its own. */
async function forClient(ada: Page, name: string): Promise<string> {
  const client = unique("Quay");
  await ada.getByRole("link", { name: "Clients", exact: true }).click();
  await ada.getByRole("button", { name: "New client" }).click();
  await ada.getByLabel("Name", { exact: true }).fill(client);
  await choose(ada, "Currency", "EUR Euro");
  await ada.getByRole("button", { name: "Add client" }).click();
  await expect(ada.getByRole("heading", { name: client })).toBeVisible();
  await createProject(ada, name);
  const url = ada.url();
  await tab(ada, "Overview").click();
  await choose(ada, "Client", client);
  await ada.getByRole("button", { name: "Save details" }).click();
  await expect(ada.getByText("Saved", { exact: true })).toBeVisible();
  return url;
}

/** From the invitation in an email to the portal. */
async function invited(browser: Browser, ada: Page, name: string, options = {}) {
  const email = address("client");
  await tab(ada, "Client").click();
  await ada.getByLabel("Email of a client").fill(email);
  await ada.getByRole("button", { name: "Invite", exact: true }).click();
  await expect(ada.getByRole("list", { name: "Invited" })).toContainText(email);
  const page = await visitor(browser, { viewport: { width: 1280, height: 1400 }, ...options });
  await passkeyDevice(page);
  await page.goto(await letter(email, "invited"));
  await finishWithPasskey(page, name);
  return { page, email };
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`from an email to a recorded approval, ${colorScheme}`, async ({ browser }) => {
    test.slow();
    const ada = await open(browser, ADA, { colorScheme });
    const name = unique("Boathouse");
    const url = await forClient(ada, name);
    const { page: kim, email } = await invited(browser, ada, "Kim Client", { colorScheme });
    await expect(kim.getByRole("heading", { name })).toBeVisible();
    await expect(kim.getByRole("heading", { name: "Nothing is waiting for you" })).toBeVisible();
    // Nothing of how the firm works
    await expect(kim.getByRole("link", { name: "Clients" })).toHaveCount(0);
    await expect(kim.getByRole("link", { name: "My time" })).toHaveCount(0);
    await noProblems(kim, "an empty portal");
    await expect(ada.getByRole("list", { name: "Clients" })).toContainText("Kim Client");

    await tab(ada, "Files").click();
    const [chooser] = await Promise.all([
      ada.waitForEvent("filechooser"),
      ada.getByRole("button", { name: "Add files", exact: true }).click(),
    ]);
    await chooser.setFiles({
      name: "Drawing.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("A boathouse"),
    });
    await expect(ada.getByRole("button", { name: "Download Drawing.txt" })).toBeVisible(READY);
    await ada.getByRole("link", { name: "Drawing.txt" }).click();
    await ada.getByRole("button", { name: "Ask for approval of version 1" }).click();
    await ada.getByLabel("Note to the client").fill("Please look at the roof");
    await noProblems(ada, "asking for approval");
    await ada.getByRole("button", { name: "Ask for approval", exact: true }).click();
    await expect(ada.getByText("Client sees this")).toBeVisible();

    await tab(ada, "Overview").click();
    const waits = ada.getByRole("region", { name: "Waiting for the client", exact: true });
    await expect(waits).toContainText("Drawing.txt");
    await noProblems(ada, "a project that waits");
    await shot(ada, `stands-${colorScheme}`);

    // It reaches an open screen by itself, and an email leads there too
    await expect(kim.getByRole("link", { name: "Approve Drawing.txt" })).toBeVisible();
    await noProblems(kim, "something waits");
    await shot(kim, `waiting-${colorScheme}`);
    const project = url.split("/p/")[1];
    sql(`UPDATE notification.notice SET email_at = now() WHERE project_id = '${project}'`);
    await kim.goto(await letter(email, "asks you to approve"));
    await expect(kim.getByRole("heading", { name: "Drawing.txt" })).toBeFocused();
    await expect(kim.getByText("Please look at the roof")).toBeVisible();
    await noProblems(kim, "the thing to approve");
    await shot(kim, `deciding-${colorScheme}`);
    await kim.getByRole("button", { name: "Approve", exact: true }).click();
    await noProblems(kim, "sure to approve");
    await kim.getByRole("dialog").getByRole("button", { name: "Approve", exact: true }).click();
    const block = kim.getByRole("table", { name: "Approval of Drawing.txt" });
    await expect(block).toContainText("Approved");
    await expect(block).toContainText("Kim Client");
    await expect(kim.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);

    await tab(ada, "Client").click();
    const record = ada.getByRole("article", { name: "Drawing.txt" });
    await expect(record).toContainText("Approved");
    await expect(record).toContainText("Kim Client");
    await noProblems(ada, "the client tab");
    await shot(ada, `client-tab-${colorScheme}`);
    await kim.setViewportSize({ width: 375, height: 812 });
    await kim.getByRole("link", { name: `All of ${name}` }).click();
    await noProblems(kim, "the portal on a phone");
    await shot(kim, `phone-${colorScheme}`);
    expect(await kim.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(375);
  });
}

test("a milestone waits for the client, who asks for changes first", async ({ browser }) => {
  test.slow();
  const ada = await open(browser, ADA);
  const name = unique("Quayside");
  const url = await forClient(ada, name);
  const { page: kim } = await invited(browser, ada, "Kim Client");
  await ada.goto(url);
  await addTask(ada, "Design agreed");
  await addTask(ada, "Internal worry");
  await row(ada, "Design agreed").getByText("Design agreed").click();
  const panel = ada.getByRole("complementary");
  await panel.getByText("Milestone: one date").click();
  const client = panel.getByRole("region", { name: "Client" });
  await client.getByText("The client sees this task").click();
  await client.getByLabel("Note to the client").fill("All rooms, both floors");
  await client.getByLabel("Note to the client").blur();
  await client.getByText("Not done before the client approves").click();
  await noProblems(ada, "the client part of a task");
  await client.scrollIntoViewIfNeeded();
  await shot(ada, "task");
  await client.getByRole("button", { name: "Ask for approval" }).click();
  await ada
    .getByRole("dialog")
    .getByRole("button", { name: "Ask for approval", exact: true })
    .click();
  await expect(client.getByText("Waiting for the client")).toBeVisible();
  // It cannot be called done yet
  await panel.getByRole("button", { name: /Status/ }).click();
  await take(ada.getByRole("option", { name: "Done" }));
  await expect(panel.getByRole("alert")).toContainText("has not approved");

  await kim.getByRole("link", { name: "Approve Design agreed" }).click();
  await expect(kim.getByText("All rooms, both floors")).toBeVisible();
  await kim.getByRole("button", { name: "Ask for changes" }).click();
  await kim.getByLabel("What should change?").fill("The kitchen is too small");
  await noProblems(kim, "asking for changes");
  await kim.getByRole("button", { name: "Send to the team" }).click();
  await expect(kim.getByText("Changes asked for")).toBeVisible();
  await kim.getByRole("button", { name: "Write a message" }).click();
  await kim.getByRole("textbox", { name: "New message" }).pressSequentially("See my sketch");
  await kim.getByRole("button", { name: "Send", exact: true }).click();
  await expect(kim.getByRole("article", { name: "Message by Kim Client" })).toBeVisible();

  await expect(client.getByText("Changes asked for")).toBeVisible();
  await panel.getByRole("tab", { name: "Comments" }).click();
  await expect(panel.getByText("See my sketch")).toBeVisible();
  await panel.getByRole("tab", { name: "Details" }).click();
  await client.getByRole("button", { name: "Ask again" }).click();
  await ada
    .getByRole("dialog")
    .getByRole("button", { name: "Ask for approval", exact: true })
    .click();
  // What it is called changes while the client is about to approve, so that does not count
  await kim.getByRole("button", { name: "Approve", exact: true }).click();
  await titleField(ada).fill("Design and price agreed");
  await titleField(ada).press("Enter");
  // The question is gone, and what the client said last stands again
  await expect(client.getByText("Changes asked for")).toBeVisible();
  await client.getByRole("button", { name: "Ask again" }).click();
  await ada
    .getByRole("dialog")
    .getByRole("button", { name: "Ask for approval", exact: true })
    .click();
  await expect(client.getByText("Waiting for the client")).toBeVisible();
  const sure = kim.getByRole("dialog");
  await expect(sure).toContainText("Approve Design agreed?");
  await sure.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(sure.getByRole("alert")).toBeVisible();
  await noProblems(kim, "too late to approve");
  await sure.getByRole("button", { name: "Cancel" }).click();
  await expect(sure).toHaveCount(0);
  await expect(kim.getByRole("heading", { name: "Design and price agreed" })).toBeVisible();
  await kim.getByRole("button", { name: "Approve", exact: true }).click();
  await kim.getByRole("dialog").getByRole("button", { name: "Approve", exact: true }).click();
  await expect(client.getByText("Approved", { exact: true })).toBeVisible();
  await panel.getByRole("button", { name: /Status/ }).click();
  await take(ada.getByRole("option", { name: "Done" }));
  await expect(row(ada, "Design and price agreed")).toContainText("Done");

  // Where it stands, on the project's own page
  await tab(ada, "Overview").click();
  const stands = ada.getByRole("region", { name: "Where it stands" });
  await expect(stands.getByRole("definition").first()).toContainText("1 of 2 tasks");
  await expect(stands.getByRole("region", { name: "Milestones, 1 of 1 reached" })).toContainText(
    "Design and price agreed",
  );
  await noProblems(ada, "where a project stands");

  // The same page for the team, with nothing to press
  await tab(ada, "Client").click();
  await ada.getByRole("link", { name: "See the project as the client does" }).click();
  await expect(ada.getByText("This is what the client sees.")).toBeVisible();
  await expect(ada.getByRole("list", { name: "Plan" })).toContainText("Design and price agreed");
  await expect(ada.getByText("Internal worry")).toHaveCount(0);
  await expect(ada.getByRole("button", { name: "Write a message" })).toHaveCount(0);
  await noProblems(ada, "the preview");
  // Pages of the firm lead a client back to their own
  await kim.goto(url);
  await expect(kim.getByRole("heading", { name: "Nothing is waiting for you" })).toBeVisible();
});
