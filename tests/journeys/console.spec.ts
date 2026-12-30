import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import {
  address,
  createOrganization,
  createProject,
  letter,
  passkeyDevice,
  signUp,
  take,
  visitor,
  written,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const CONSOLE = "http://localhost:55175";
const CORE = resolve(import.meta.dirname, "../../services/core");
const WHY = "Ticket 4711: a customer asked for help";

/** What only someone with access to the server can do. */
const command = (...words: string[]) =>
  execFileSync("uv", ["run", "python", "-m", "core.operator", ...words], {
    cwd: CORE,
    encoding: "utf8",
  }).trim();

test("an operator helps a customer, who decides what they see", async ({ browser }) => {
  test.slow();
  const owner = await visitor(browser);
  const email = address("owner");
  await signUp(owner, email, "Olive Owner");
  const name = `Olive ${Date.now()}`;
  const org = await createOrganization(owner, name);
  await createProject(owner, "Secret garden");

  const page = await visitor(browser, { baseURL: CONSOLE });
  await passkeyDevice(page);
  const operator = address("operator");
  await page.goto(command("add", operator, "Olu", "Operator"));
  await noProblems(page, "setting up a key");
  await page.getByRole("button", { name: "Set up this key" }).click();
  await expect(page.getByRole("heading", { name: "Your key is set up" })).toBeVisible();
  await page.getByRole("link", { name: "Sign in" }).click();
  const enter = page.getByRole("button", { name: "Use your key" });
  await expect(enter).toBeDisabled();
  await page.getByLabel("What brings you here").fill(WHY);
  await noProblems(page, "signing in to the console");
  await enter.click();

  // Found by the owner's address
  await expect(page.getByText("60 min left")).toBeVisible();
  await page.getByRole("searchbox").fill(email);
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
  await expect(page.getByText("Secret garden")).toHaveCount(0);
  await noProblems(page, "an organization in the console");

  // Ask to look
  await page.getByRole("button", { name: "Ask its owners" }).click();
  await page.getByLabel("Tell its owners").fill("We want to find out why your export failed.");
  await page.getByLabel("Reason").fill(WHY);
  await noProblems(page, "asking to look");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // The owner follows the letter and allows it
  await owner.goto(await letter(email, "Stratum support asks to look"));
  const support = owner.getByRole("region", { name: "Help from support" });
  await expect(support.getByText("Support cannot look.")).toBeVisible();
  await support.getByRole("button", { name: "Let support look" }).click();
  await noProblems(owner, "letting support look");
  await owner.getByRole("button", { name: "Allow", exact: true }).click();
  await expect(support.getByText(/Support may look until/)).toBeVisible();

  // Nothing can be chosen before the names are there, because the press would be lost
  await page.route("**/tables", async (route) => {
    await new Promise((done) => setTimeout(done, 1000));
    await route.continue();
  });
  await page.reload();
  const what = page.getByRole("button", { name: /What to look at/ });
  await expect(what).toBeDisabled();
  await what.click();
  await take(page.getByRole("option", { name: "projects", exact: true }));
  await page.getByLabel("Reason").fill(WHY);
  await page.getByRole("button", { name: "Look", exact: true }).click();
  await expect(page.getByRole("cell", { name: "Secret garden" })).toBeVisible();
  await noProblems(page, "looking at content");
  if (process.env.PICTURES) {
    await page.screenshot({ path: `${process.env.PICTURES}/console.png`, fullPage: true });
    await owner.screenshot({ path: `${process.env.PICTURES}/support.png`, fullPage: true });
  }

  // Ended while it is on screen: the next look shows nothing, and what was there goes
  await support.getByRole("button", { name: "End it now" }).click();
  await expect(support.getByText("Support cannot look.")).toBeVisible();
  await page.getByRole("button", { name: "Look", exact: true }).click();
  await expect(page.getByRole("button", { name: "Ask its owners" })).toBeVisible();
  await expect(page.getByText("Secret garden")).toHaveCount(0);
  const looked = owner.getByRole("row", { name: /Support looked/ });
  await expect(async () => {
    await owner.goto(`/o/${org}/audit`);
    await expect(looked).toContainText("Stratum support", { timeout: 2_000 });
  }).toPass({ timeout: 15_000 });
  await expect(owner.getByText(WHY)).toHaveCount(0);

  // Limits, then closed and opened again. The owner's open page notices by itself
  await page.getByLabel("People", { exact: true }).fill("3");
  await page.getByRole("button", { name: "Save plan and limits" }).click();
  await page.getByLabel("Reason").fill(WHY);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Changed plan or limits")).toBeVisible();
  await expect(page.getByLabel("People", { exact: true })).toHaveValue("3");
  await page.getByRole("button", { name: "Suspend", exact: true }).click();
  const sure = page.getByRole("dialog");
  await sure.getByLabel("Tell its owners").fill("We saw sign-ins that do not look like yours.");
  await sure.getByLabel("Reason").fill(WHY);
  await sure.getByRole("button", { name: "Suspend" }).click();
  await expect(page.getByText("Suspended", { exact: true })).toBeVisible();
  await owner.goto(`/o/${org}`);
  await expect(owner.getByRole("heading", { name: `${name} is closed for now` })).toBeVisible();
  await noProblems(owner, "a suspended organization");
  expect(await written(email, "is closed for now")).toContain("do not look like yours");
  await page.getByRole("button", { name: "Open again" }).click();
  await sure.getByLabel("Reason").fill(WHY);
  await sure.getByRole("button", { name: "Open again" }).click();
  await expect(page.getByText("Open", { exact: true })).toBeVisible();
  await owner.getByRole("button", { name: "Check again" }).click();
  await expect(owner.getByRole("navigation", { name: "Organization", exact: true })).toBeVisible();

  // AI is stopped for everyone, and this one may try it
  const ai = page.getByRole("region", { name: "AI", exact: true });
  await ai.getByRole("button", { name: "Let it use AI" }).click();
  await sure.getByLabel("Reason").fill(WHY);
  await noProblems(page, "letting an organization use AI");
  await sure.getByRole("button", { name: "Let it use AI" }).click();
  await expect(ai.getByRole("button", { name: "Take AI away" })).toBeVisible();

  // The rest of the console
  await page.getByRole("link", { name: "System" }).click();
  await expect(page.getByRole("heading", { name: "Work in the background" })).toBeVisible();
  await expect(ai.getByRole("button", { name: "Open AI to everyone" })).toBeVisible();
  await ai.getByRole("link", { name }).click();
  await ai.getByRole("button", { name: "Take AI away" }).click();
  await sure.getByLabel("Reason").fill(WHY);
  await sure.getByRole("button", { name: "Take AI away" }).click();
  await expect(ai.getByRole("button", { name: "Let it use AI" })).toBeVisible();
  await expect(page.getByText("Took AI away from it")).toBeVisible();
  await page.getByRole("link", { name: "System" }).click();
  await noProblems(page, "the system in the console");
  if (process.env.PICTURES) {
    await page.screenshot({ path: `${process.env.PICTURES}/system.png`, fullPage: true });
  }
  await page.getByRole("link", { name: "Log", exact: true }).click();
  await expect(page.getByText(WHY).first()).toBeVisible();
  await page.emulateMedia({ colorScheme: "dark" });
  await noProblems(page, "the log in the console, in the dark");

  // Out and in again
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByText(WHY)).toHaveCount(0);
  await page.getByLabel("What brings you here").fill(WHY);
  await enter.click();
  await expect(page.getByRole("heading", { name: "Log" })).toBeVisible();

  // Ended by command, at once
  command("end", operator);
  await page.getByRole("link", { name: "Organizations" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});
