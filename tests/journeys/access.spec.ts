import type { Page } from "@playwright/test";
import {
  ADA,
  address,
  addTask,
  code,
  createProject,
  letter,
  open,
  passkeyDevice,
  reach,
  readable,
  row,
  titleField,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

/** Kept only when asked for: SHOTS=folder make journeys */
const shot = async (page: Page, name: string) => {
  if (process.env.SHOTS) {
    await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, fullPage: true });
  }
};

for (const colorScheme of ["light", "dark"] as const) {
  test(`every screen passes the accessibility rules, ${colorScheme}`, async ({ browser }) => {
    const page = await open(browser, ADA, { colorScheme });
    const title = unique("Checked");
    await addTask(page, title);
    await noProblems(page, "task list");
    await page.getByRole("button", { name: "Filter and sort" }).click();
    await noProblems(page, "filter");
    await page.getByRole("button", { name: "Filter and sort" }).click();
    await page.getByRole("link", { name: "Board", exact: true }).click();
    await expect(page.getByRole("grid", { name: "Backlog" })).toBeVisible();
    await noProblems(page, "board");
    await page.getByRole("link", { name: "List", exact: true }).click();
    await row(page, title).click();
    await expect(titleField(page)).toBeVisible();
    await noProblems(page, "task panel");
    await page.getByRole("button", { name: "Add description" }).click();
    await expect(page.getByRole("textbox", { name: "Description" })).toBeFocused();
    await noProblems(page, "description editor");
    await page.getByRole("button", { name: "Discard" }).click();
    await page.getByRole("tab", { name: "History" }).click();
    await expect(page.getByText("Created the task")).toBeVisible();
    await noProblems(page, "task history");
    await page.getByRole("tab", { name: "Details" }).click();
    await page.getByRole("button", { name: /Status/ }).click();
    await expect(page.getByRole("option", { name: "Done" })).toBeVisible();
    await noProblems(page, "status menu");
    await page.keyboard.press("Escape");
    await page.keyboard.press("Escape");
    await page.getByRole("link", { name: "Overview", exact: true }).click();
    await expect(page.getByRole("button", { name: "Save details" })).toBeVisible();
    await noProblems(page, "project overview");
    await shot(page, `Overview ${colorScheme}`);
    await page.getByRole("link", { name: "Setup", exact: true }).click();
    await expect(page.getByLabel("New label")).toBeVisible();
    await noProblems(page, "project setup");
    await shot(page, `Setup ${colorScheme}`);
    await page.getByRole("link", { name: "Trash", exact: true }).click();
    await expect(page.getByText("Deleted tasks stay here for 30 days")).toBeVisible();
    await noProblems(page, "trash");
    await page.getByRole("link", { name: "Members", exact: true }).click();
    await expect(page.getByRole("button", { name: "Add to project" })).toBeVisible();
    await noProblems(page, "project members");
    await shot(page, `Members ${colorScheme}`);
    for (const [link, heading] of [
      ["My Work", "My Work"],
      ["All projects", "Projects"],
      ["Clients", "Clients"],
      ["Teams", "Teams"],
      ["New project", "New project"],
      ["People", "People"],
      ["Settings", "Organization settings"],
      ["Audit log", "Audit log"],
      ["Your organizations", "Your organizations"],
      ["Ada Lindqvist", "Your account"],
    ] as const) {
      await page.getByRole("link", { name: link, exact: true }).click();
      await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
      await expect(page.getByText(/^Loading/)).toHaveCount(0);
      await noProblems(page, heading);
      await shot(page, `${heading} ${colorScheme}`);
    }
    await page.goBack();
    await page.goBack();
    await page.goBack();
    await page.goBack();
    await page.getByRole("button", { name: "Manage Ben Okafor" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await noProblems(page, "manage someone");
    await shot(page, `manage ${colorScheme}`);
    await page.goto("/o/00000000-0000-7000-8000-000000000000");
    await expect(page.getByRole("heading", { name: "Nothing here" })).toBeVisible();
    await noProblems(page, "nothing here");
  });
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`every page before signing in passes too, ${colorScheme}`, async ({ browser }) => {
    const page = await visitor(browser, { colorScheme });
    // As it looks once Google and Microsoft are set up
    await page.route("**/v1/auth/providers", (r) => r.fulfill({ json: ["google", "microsoft"] }));
    const check = async (heading: string) => {
      await expect(page.getByRole("heading", { name: heading })).toBeVisible();
      await noProblems(page, heading);
      await shot(page, `${heading} ${colorScheme}`);
    };
    await page.goto("/sign-in");
    await page.getByLabel("Email").fill("nobody@example.test");
    await page.getByLabel("Password").fill("wrong");
    await page.getByRole("button", { name: "Continue with password" }).click();
    await expect(page.getByRole("alert")).toContainText("not right");
    await check("Sign in");
    await page.goto("/recover");
    await check("Get back in");
    await page.goto("/start");
    await check("This link no longer works");
    const email = address("axe");
    await page.goto("/sign-up");
    await check("Create an account");
    await page.getByLabel("Email").fill(email);
    await page.getByRole("button", { name: "Email me a link" }).click();
    await check("Check your email");
    await page.goto(await letter(email, "Finish creating"));
    await check("Set up your account");
    await page.getByLabel("Your name").fill("Axe Person");
    await page.getByLabel("New password").fill("four words nobody would guess");
    await page.getByRole("button", { name: "Use a password instead" }).click();
    await check("Add your authenticator app");
    const secret = readable(await page.locator(".secret").innerText());
    await page.getByLabel("Code from the app").fill(code(secret));
    await page.getByRole("button", { name: "Check code" }).click();
    await check("Keep your recovery codes");
  });
}

test("signing up and starting an organization work with only a keyboard", async ({ browser }) => {
  const page = await visitor(browser);
  await passkeyDevice(page);
  const email = address("keys");
  const press = async (...keys: string[]) => {
    for (const key of keys) await page.keyboard.press(key);
  };
  await page.goto("/sign-up");
  await expect(page.getByLabel("Email")).toBeVisible();
  await press("Tab");
  await page.keyboard.type(email);
  await press("Enter");
  // Each new step takes the focus, so it is read out
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeFocused();
  await page.goto(await letter(email, "Finish creating"));
  await expect(page.getByLabel("Your name")).toBeVisible();
  await press("Tab");
  await page.keyboard.type("Keys Person");
  await press("Tab", "Enter");
  await expect(page.getByRole("heading", { name: "Keep your recovery codes" })).toBeFocused();
  await press("Tab", "Tab", "Space", "Tab", "Enter");
  await expect(page.getByRole("heading", { name: "Your organizations" })).toBeVisible();
  await page.getByLabel("Organization name").focus();
  await page.keyboard.type(unique("By keyboard"));
  await press("Enter");
  await expect(page.getByRole("heading", { name: "No projects yet" })).toBeVisible();
});

test("the whole slice works with only a keyboard", async ({ browser }) => {
  const page = await open(browser, ADA);
  const title = unique("Keyboard");
  await page.getByLabel("New task title").focus();
  await page.keyboard.type(title);
  await page.keyboard.press("Enter");
  await expect(row(page, title)).toBeVisible();
  await expect(page.getByLabel("New task title")).toBeFocused();
  // Past what chooses the tasks, into the table, to the last row, and open it
  for (const next of [
    page.getByRole("button", { name: /View$/ }),
    page.getByRole("searchbox"),
    page.getByRole("button", { name: "Filter and sort" }),
    ...["List", "Board", "Gantt", "Calendar"].map((name) =>
      page.getByRole("link", { name, exact: true }),
    ),
  ]) {
    await page.keyboard.press("Tab");
    await expect(next).toBeFocused();
  }
  await page.keyboard.press("Tab");
  await page.keyboard.press("End");
  // Tests running beside this one add tasks to the same project, so ours may not be last
  await expect(async () => {
    const focused = page.locator(".tasks [data-key]:focus");
    if (!(await focused.textContent())?.includes(title)) await page.keyboard.press("ArrowUp");
    await expect(row(page, title)).toBeFocused({ timeout: 100 });
  }).toPass({ timeout: 5000 });
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: title })).toBeFocused();
  const status = page.getByRole("button", { name: /Status/ });
  await expect(async () => {
    await page.keyboard.press("Tab");
    await expect(status).toBeFocused({ timeout: 50 });
  }).toPass({ timeout: 5000, intervals: [0] });
  await page.keyboard.press("Enter");
  await expect(page.getByRole("listbox")).toBeVisible();
  await page.keyboard.type("Done");
  await page.keyboard.press("Enter");
  // At once, as a fast typist would
  await page.keyboard.press("Escape");
  await expect(titleField(page)).toHaveCount(0);
  await expect(row(page, title)).toBeFocused();
  await expect(row(page, title)).toContainText("Done");
});

test("a long list stays where it is while a task is open", async ({ browser }) => {
  const page = await open(browser, ADA, { viewport: { width: 1280, height: 480 } });
  // Other journeys add tasks to the sample project, and its rows would move meanwhile
  await createProject(page, unique("Long"));
  const title = unique("Checked");
  for (let i = 0; i < 14; i++) await addTask(page, unique("Checked"));
  await addTask(page, title);
  await reach(page, title);
  const at = async () => (await row(page, title).boundingBox())?.y ?? Number.NaN;
  // Just after a scroll the list lets the pointer through, and a click would scroll again to try
  await expect
    .poll(() =>
      row(page, title).evaluate((r) => {
        const { x, y, width, height } = r.getBoundingClientRect();
        return r.contains(document.elementFromPoint(x + width / 2, y + height / 2));
      }),
    )
    .toBe(true);
  const before = await at();
  expect(await page.evaluate(() => scrollY)).toBeGreaterThan(100);
  await row(page, title).click();
  await expect(titleField(page)).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();
  await expect(titleField(page)).toBeHidden();
  await expect(row(page, title)).toBeFocused();
  expect(Math.abs((await at()) - before)).toBeLessThan(5);
});

test("nothing is cut off on a phone", async ({ browser }) => {
  const page = await open(browser, ADA, { viewport: { width: 320, height: 640 }, hasTouch: true });
  // Other journeys add tasks to the sample project, and only a few fit on a phone
  await createProject(page, unique("Phone"));
  // Other systems draw letters a little wider
  await page.addStyleTag({ content: "body { letter-spacing: 0.4px }" });
  const title = unique("On a phone, a title long enough to wrap on to the next line");
  await addTask(page, title);
  const overflow = () =>
    page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
  expect(await overflow()).toBe(0);
  await row(page, title).tap();
  await expect(titleField(page)).toBeVisible();
  expect(await overflow()).toBe(0);
  await page.getByRole("button", { name: "Close" }).tap();
  await expect(row(page, title)).toBeVisible();
  await page.getByRole("link", { name: "Board", exact: true }).tap();
  await expect(page.getByRole("grid", { name: "Backlog" })).toBeVisible();
  expect(await overflow(), "board").toBe(0);
  for (const link of ["New project", "People", "Settings", "Audit log", "Ada Lindqvist"]) {
    await page.getByRole("link", { name: link, exact: true }).tap();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText(/^Loading/)).toHaveCount(0);
    expect(await overflow(), link).toBe(0);
    await shot(page, `phone ${link}`);
  }
});
