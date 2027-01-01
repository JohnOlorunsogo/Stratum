/** AI from connecting a model to a status that is posted, and off again without a trace. The model is
 * the stand-in of `make dev`. */
import type { Browser, Page } from "@playwright/test";
import { letIntoAi, STAND_IN } from "./ai.ts";
import {
  address,
  addTask,
  createOrganization,
  createProject,
  pick,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const SHOTS = process.env.SHOTS;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
};
const sheet = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

/** By the rules in both themes. */
async function inBoth(page: Page, name: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await noProblems(page, `${name}, ${colorScheme}`);
    await shot(page, `ai-${name.replaceAll(" ", "-")}-${colorScheme}`);
  }
  await page.emulateMedia({ colorScheme: null });
}

async function connect(page: Page, model: string) {
  const form = page.getByRole("form", { name: "Connect a model" });
  await pick(page, /Where it runs/, "Another provider");
  await form.getByLabel("Address").fill(STAND_IN);
  await form.getByLabel("Name of the model").fill(model);
  await form.getByLabel("Key").fill("local");
  await form.getByRole("button", { name: "Connect model" }).click();
}

test("a firm connects a model, posts a status that began as a draft, and switches AI off", async ({
  browser,
}) => {
  test.setTimeout(180_000);
  const page = await visitor(browser);
  await signUp(page, address("ines"), "Ines Falk");
  const org = await createOrganization(page, unique("Falk Bridges"));
  const settings = page.getByRole("link", { name: "Settings", exact: true });

  // Before operators open it, nothing says that there is such a thing
  await settings.click();
  await expect(sheet(page, "Security rules")).toBeVisible();
  await expect(sheet(page, "AI")).toHaveCount(0);
  await page.goto(`/o/${org}/ai`);
  await expect(page.getByRole("heading", { name: "Nothing here" })).toBeVisible();
  await expect(page.getByRole("main")).toHaveCount(1);
  await noProblems(page, "a page that is not there");
  letIntoAi(org);
  await page.goto(`/o/${org}/settings`);
  await expect(sheet(page, "AI").getByText("AI is off.")).toBeVisible();
  await page.getByRole("link", { name: "Settings of AI" }).click();
  await expect(page.getByRole("heading", { name: "AI", level: 1 })).toBeVisible();
  await expect(page.getByText("Nowhere. No model is chosen")).toBeVisible();
  await expect(sheet(page, "Models")).toHaveCount(0);
  await inBoth(page, "off");

  await page.getByRole("switch", { name: "AI" }).click({ force: true });
  await expect(page.getByRole("dialog", { name: "Switch AI on?" })).toBeVisible();
  await noProblems(page, "asking before AI is switched on");
  await page.getByRole("button", { name: "Switch on" }).click();
  await expect(page.getByRole("switch", { name: "AI" })).toBeChecked();

  // One that does not exist, then one that works
  await connect(page, "no-such-model");
  const wrong = page.getByRole("region", { name: /^no-such-model at/ });
  await expect(wrong.getByText(/^Nothing answers under this address/)).toBeVisible({
    timeout: 60_000,
  });
  await expect(wrong.getByText("Not tested yet.")).toHaveCount(0);
  await expect(wrong.getByText("Chosen", { exact: true })).toBeVisible();
  const models = sheet(page, "Models");
  await expect(models.getByText(/so nobody gets a draft/)).toBeVisible();
  await inBoth(page, "a model that fails");
  await wrong.getByRole("button", { name: /^Remove/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(wrong).toHaveCount(0);

  // A key goes nowhere but where it was typed for, and a refusal is about that place alone
  const form = page.getByRole("form", { name: "Connect a model" });
  await pick(page, /Where it runs/, "Another provider");
  await form.getByLabel("Address").fill("http://192.168.0.9/v1");
  await form.getByLabel("Name of the model").fill("tells");
  await form.getByLabel("Key").fill("local");
  await form.getByRole("button", { name: "Connect model" }).click();
  await expect(form.getByRole("alert")).toBeVisible();
  await pick(page, /Where it runs/, "OpenAI");
  await expect(form.getByRole("alert")).toHaveCount(0);
  await expect(form.getByLabel("Key")).toHaveValue("");

  await connect(page, "tells");
  const model = page.getByRole("region", { name: /^tells at/ });
  await expect(model.getByText(/^For /)).toBeVisible({ timeout: 90_000 });
  await expect(model.getByText("Does the work")).toBeVisible();
  await expect(models.getByText(/so nobody gets a draft/)).toHaveCount(0);
  await expect(page.getByText(/^127\.0\.0\.1:58091, to the model/)).toBeVisible();
  await inBoth(page, "a model that works");
  // The test was counted
  await expect(page.getByRole("cell", { name: "Model tests" })).toBeVisible();
  const limit = page.getByLabel("Tokens a month at most");
  await limit.fill("10");
  await page.getByRole("button", { name: "Save limit" }).click();
  await expect(page.getByText(/of 10 tokens$/)).toBeVisible();
  await expect(limit).toBeFocused();
  await expect(page.getByText(/^The limit is reached/)).toBeVisible();
  await inBoth(page, "at the limit");
  await limit.fill("2,000,000");
  await page.getByRole("button", { name: "Save limit" }).click();
  await expect(page.getByText(/of 2,000,000 tokens$/)).toBeVisible();
  await expect(page.getByText(/^The limit is reached/)).toHaveCount(0);

  // The status, by keyboard alone from here
  await page.goto(`/o/${org}/projects`);
  await createProject(page, "Harbor bridge");
  await addTask(page, "Survey the ground");
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  const going = sheet(page, "How it is going");
  const why = going.getByRole("textbox", { name: /^Why/ });
  await why.fill("We began.");
  await going.getByRole("button", { name: "Draft with AI" }).focus();
  await page.keyboard.press("Enter");
  const draft = page.getByRole("region", { name: "Drafted by AI" });
  await expect(draft.getByText(/^No status was posted yet/).first()).toBeVisible({
    timeout: 60_000,
  });
  await expect(draft.getByText(/^Made .*, from the project as it was then\.$/)).toBeVisible();
  await inBoth(page, "a draft");
  // Both are still there after going away
  await page.reload();
  await expect(draft).toBeVisible();
  await expect(why).toHaveValue("We began.");
  await draft.getByRole("button", { name: "Use this text" }).focus();
  await page.keyboard.press("Enter");
  await expect(draft).toHaveCount(0);
  await expect(why).toBeFocused();
  await expect(why).toHaveValue(/^We began\.\n\n.*No status was posted yet/);
  await expect(why).toBeInViewport({ ratio: 0.95 });
  await inBoth(page, "a draft in the form");
  // The draft is used up, so the form is the only place that has it
  await pick(page, /The project is/, "At risk");
  const written = await why.inputValue();
  await page.getByRole("link", { name: "Members", exact: true }).click();
  await expect(why).toHaveCount(0);
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await expect(why).toHaveValue(written);
  await expect(page.getByRole("button", { name: /The project is/ })).toContainText("At risk");
  await why.focus();
  await page.keyboard.press("ControlOrMeta+ArrowDown");
  await page.keyboard.type(" The client is happy.");
  await going.getByRole("button", { name: "Post update" }).focus();
  await page.keyboard.press("Enter");
  await expect(going.getByText(/Drafted with AI/)).toBeVisible();
  await expect(going.getByText(/The client is happy\./)).toBeVisible();
  await expect(why).toHaveValue("");
  await inBoth(page, "a posted status");
  // What was posted does not come back
  await page.reload();
  await expect(going.getByText(/Drafted with AI/)).toBeVisible();
  await expect(why).toHaveValue("");

  // Another draft, of what came since, and no thanks
  await page.getByRole("link", { name: "Tasks", exact: true }).click();
  await addTask(page, "Order the steel");
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await going.getByRole("button", { name: "Draft with AI" }).click();
  await expect(draft).toBeVisible({ timeout: 60_000 });
  await draft.getByRole("button", { name: "No thanks" }).click();
  await pick(page, /Why/, "I do not need it");
  await noProblems(page, "dropping a draft");
  await page.getByRole("button", { name: "Drop it" }).click();
  await expect(draft).toHaveCount(0);

  // Off: no button, no word about it but on what was posted
  const overview = page.url();
  await page.goto(`/o/${org}/ai`);
  await page.getByRole("switch", { name: "AI" }).click({ force: true });
  await page.getByRole("button", { name: "Switch off" }).click();
  await expect(page.getByRole("switch", { name: "AI" })).not.toBeChecked();
  await inBoth(page, "off again");
  await page.goto(overview);
  await expect(going.getByRole("button", { name: "Post update" })).toBeVisible();
  await expect(page.getByRole("button", { name: /\bAI\b/ })).toHaveCount(0);
  await expect(page.locator("main").getByText(/\bAI\b/)).toHaveCount(1);
  await expect(going.getByText(/Drafted with AI/)).toBeVisible();
});

/** An owner with a project, whose organization has this model at work. */
async function having(browser: Browser, model: string) {
  const page = await visitor(browser);
  await signUp(page, address("ines"), "Ines Falk");
  const org = await createOrganization(page, unique("Falk Bridges"));
  letIntoAi(org);
  await page.goto(`/o/${org}/ai`);
  await page.getByRole("switch", { name: "AI" }).click({ force: true });
  await page.getByRole("button", { name: "Switch on" }).click();
  await connect(page, model);
  const it = page.getByRole("region", { name: new RegExp(`^${model} at`) });
  await expect(it.getByText(/^For /)).toBeVisible({ timeout: 90_000 });
  await page.goto(`/o/${org}/projects`);
  await createProject(page, "Harbor bridge");
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  return { page, org, form: sheet(page, "How it is going") };
}

test("when no draft is good enough, what was found is still there", async ({ browser }) => {
  test.setTimeout(180_000);
  const { page, form } = await having(browser, "stubborn");
  await form.getByRole("button", { name: "Draft with AI" }).click();
  await expect(form.getByText(/^No good draft this time/)).toBeVisible({ timeout: 60_000 });
  const found = page.getByRole("region", { name: "What it found" });
  await expect(found.getByText(/^No status was posted yet/)).toBeVisible();
  await expect(form.getByRole("button", { name: "Try again" })).toBeEnabled();
  await inBoth(page, "no good draft");
  // Someone can write it without
  await form.getByRole("textbox", { name: /^Why/ }).fill("We began.");
  await form.getByRole("button", { name: "Post update" }).click();
  await expect(form.getByText("We began.")).toBeVisible();
  await expect(form.getByText(/Drafted with AI/)).toHaveCount(0);
});

test("a draft can be stopped, and fits a narrow screen", async ({ browser }) => {
  test.setTimeout(180_000);
  const { page, form } = await having(browser, "slow");
  await page.setViewportSize({ width: 320, height: 640 });
  await form.getByRole("button", { name: "Draft with AI" }).click();
  await expect(form.getByText(/^Reading what changed/)).toBeVisible();
  await noProblems(page, "while it writes");
  await form.getByRole("button", { name: "Stop" }).click();
  await expect(form.getByText("Stopped.")).toBeAttached();
  await form.getByRole("button", { name: "Draft with AI" }).click();
  await expect(page.getByRole("region", { name: "Drafted by AI" })).toBeVisible({
    timeout: 60_000,
  });
  await inBoth(page, "a draft on a narrow screen");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

test("an empty draft closes at once, and one that AI takes along says so", async ({ browser }) => {
  test.setTimeout(180_000);
  const { page, org, form } = await having(browser, "tells");
  const draft = page.getByRole("region", { name: "Drafted by AI" });
  const ask = form.getByRole("button", { name: "Draft with AI" });
  await form.getByRole("textbox", { name: /^Why/ }).fill("We began.");
  await form.getByRole("button", { name: "Post update" }).click();
  await expect(form.getByText("We began.")).toBeVisible();
  await ask.click();
  await expect(draft.getByText("There was nothing new to report.")).toBeVisible({
    timeout: 60_000,
  });
  await inBoth(page, "nothing new");
  await draft.getByRole("button", { name: "Close" }).click();
  await expect(draft).toHaveCount(0);
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const overview = page.url();
  await ask.click();
  await expect(draft).toBeVisible({ timeout: 60_000 });
  // Someone switches AI off elsewhere
  const other = await page.context().newPage();
  await other.goto(`/o/${org}/ai`);
  await other.getByRole("switch", { name: "AI" }).click({ force: true });
  await other.getByRole("button", { name: "Switch off" }).click();
  await expect(other.getByRole("switch", { name: "AI" })).not.toBeChecked();
  await draft.getByRole("button", { name: "Close" }).click();
  const gone = form.getByText(/^AI is no longer available here/);
  await expect(gone).toBeVisible();
  await expect(draft).toHaveCount(0);
  expect(await page.evaluate(() => document.activeElement !== document.body)).toBe(true);
  await inBoth(page, "AI went while a draft was open");
  // Said once
  await page.goto(overview);
  await expect(form.getByRole("button", { name: "Post update" })).toBeVisible();
  await expect(gone).toHaveCount(0);
});
