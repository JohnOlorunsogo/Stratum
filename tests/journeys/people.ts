import { createHmac, randomInt } from "node:crypto";
import {
  type Browser,
  type BrowserContext,
  expect,
  type Locator,
  type Page,
} from "@playwright/test";

/** From services/core/src/core/seed.py. Local only. */
export const PASSWORD = "local development only";
const APP_SECRET = Buffer.from("stratum local only..");
export const ADA = "ada@northwind.test"; // owns the organization and leads the project
export const BEN = "ben@northwind.test"; // contributor
export const CLEO = "cleo@northwind.test"; // viewer
export const SEEDED = [ADA, BEN, CLEO];

type Options = Parameters<Browser["newContext"]>[0];

/** What an authenticator app shows. `ahead` counts in steps of 30 seconds. */
export function code(secret: Buffer = APP_SECRET, ahead = 0): string {
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + ahead));
  const hash = createHmac("sha1", secret).update(step).digest();
  const at = (hash.at(-1) as number) & 15;
  return String((hash.readUInt32BE(at) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

export function readable(base32: string): Buffer {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = [...base32.replace(/[^A-Z2-7]/g, "")]
    .map((c) => alphabet.indexOf(c).toString(2).padStart(5, "0"))
    .join("");
  return Buffer.from((bits.match(/.{8}/g) ?? []).map((b) => Number.parseInt(b, 2)));
}

/** Someone at an address of their own, as in life. Attempts are counted by address. */
export async function visitor(browser: Browser, options: Options = {}): Promise<Page> {
  const context = await browser.newContext({
    ...options,
    extraHTTPHeaders: {
      "x-forwarded-for": `10.${randomInt(256)}.${randomInt(256)}.${randomInt(1, 255)}`,
    },
  });
  return context.newPage();
}

/** Where the setup keeps the session of someone in the sample data. */
export const kept = (email: string) => `.sessions/${email}.json`;

export async function open(browser: Browser, email: string, options: Options = {}): Promise<Page> {
  // Journeys beside this one add tasks here too, and only rows near the visible part are drawn. In
  // a tall window that is all of them
  const viewport = { width: 1280, height: 3000 };
  const page = await visitor(browser, { viewport, ...options, storageState: kept(email) });
  // By its address, because other journeys add projects and clients around it
  const { organizations } = await (await page.request.get("/v1/me")).json();
  const org = organizations.find((o: { name: string }) => o.name === "Northwind Studio").id;
  const found = await page.request.get(`/v1/orgs/${org}/projects?q=Harbor%20website`);
  await page.goto(`/o/${org}/p/${(await found.json()).items[0].id}`);
  await expect(page.getByRole("heading", { name: "Harbor website" })).toBeVisible();
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  return page;
}

export async function signIn(page: Page, email: string, password: string, secret?: Buffer) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Continue with password" }).click();
  // A code works once, so one that was just used means waiting for the next
  await expect(async () => {
    await page.getByLabel("Code").fill(code(secret));
    await page.getByRole("button", { name: "Check code" }).click();
    await expect(page.getByRole("navigation", { name: "Organization", exact: true })).toBeVisible({
      timeout: 3_000,
    });
  }).toPass({ timeout: 45_000, intervals: [5_000] });
}

/** A device that makes and uses passkeys, and always recognizes its owner. */
export async function passkeyDevice(page: Page): Promise<void> {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("WebAuthn.enable");
  await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      transport: "internal",
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });
}

const MAIL = "http://localhost:58025/api/v1";

/** What the newest letter to someone says, about something. */
export async function written(to: string, about: string): Promise<string> {
  let says = "";
  await expect(async () => {
    const query = encodeURIComponent(`to:"${to}" subject:"${about}"`);
    const found = (await (await fetch(`${MAIL}/search?query=${query}`)).json()) as {
      messages: { ID: string }[];
    };
    expect(found.messages.length).toBeGreaterThan(0);
    const letter = (await (await fetch(`${MAIL}/message/${found.messages[0]?.ID}`)).json()) as {
      Text: string;
    };
    says = letter.Text;
  }).toPass({ timeout: 15_000 });
  return says;
}

/** The link in it. */
export async function letter(to: string, about: string): Promise<string> {
  const link = /https?:\/\/\S+/.exec(await written(to, about))?.[0] ?? "";
  expect(link).toContain("http");
  return link;
}

export const address = (who: string, domain = "journey.test") =>
  `${who}-${crypto.randomUUID().slice(0, 8)}@${domain}`;

/** From the emailed link to a working account, with a passkey. */
export async function finishWithPasskey(page: Page, name: string): Promise<string[]> {
  await page.getByLabel("Your name").fill(name);
  await page.getByRole("button", { name: "Create a passkey" }).click();
  return keepCodes(page);
}

export async function keepCodes(page: Page): Promise<string[]> {
  await expect(page.getByRole("heading", { name: "Keep your recovery codes" })).toBeVisible();
  const codes = await page.locator(".codes li").allTextContents();
  expect(codes).toHaveLength(10);
  await page.getByText("I have saved these codes").click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  return codes;
}

export async function signUp(page: Page, email: string, name: string): Promise<string[]> {
  await passkeyDevice(page);
  await page.goto("/sign-up");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Email me a link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  await page.goto(await letter(email, "Finish creating"));
  const codes = await finishWithPasskey(page, name);
  await expect(page.getByRole("heading", { name: "Your organizations" })).toBeVisible();
  return codes;
}

export async function createOrganization(page: Page, name: string): Promise<string> {
  await page.goto("/organizations");
  await page.getByLabel("Organization name").fill(name);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { name: "No projects yet" })).toBeVisible();
  return new URL(page.url()).pathname.split("/")[2] as string;
}

export async function createProject(page: Page, name: string, everyone = false): Promise<void> {
  await page.getByRole("link", { name: "New project" }).click();
  await page.getByLabel("Project name").fill(name);
  // The suggested code comes from the name, and earlier runs may have taken it
  await page.getByLabel("Code").fill(`J${crypto.randomUUID().replaceAll("-", "").slice(0, 8)}`);
  if (everyone) {
    await page.getByRole("button", { name: /Who can see it/ }).click();
    await page.getByRole("option", { name: "Everyone in the organization" }).click();
  }
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
}

export async function invite(page: Page, email: string): Promise<string> {
  await page.getByRole("link", { name: "People" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByText(`Invitation sent to ${email}`)).toBeVisible();
  return letter(email, "invited you");
}

export const cookieOf = async (context: BrowserContext, name: string) =>
  (await context.cookies()).find((c) => c.name === name)?.value;

export const unique = (words: string) => `${words} ${crypto.randomUUID().slice(0, 8)}`;

export async function addTask(page: Page, title: string): Promise<void> {
  await page.getByLabel("New task title").fill(title);
  await page.getByRole("button", { name: "Add task" }).click();
  await reach(page, title);
}

/** Scroll to a task near the end of the list, where new ones go. Only rows near the visible part
 * are drawn. */
export async function reach(page: Page, title: string): Promise<void> {
  await expect(async () => {
    await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await expect(row(page, title)).toBeVisible({ timeout: 200 });
  }).toPass({ timeout: 5_000 });
}

export const pick = async (page: Page, field: string | RegExp, option: string) => {
  await page.getByRole("button", { name: field }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
};

/** From a field that narrows its list while typing. */
export async function choose(page: Page, field: string, option: string): Promise<void> {
  const input = page.getByRole("combobox", { name: field });
  // As a person would: get there, then type. A scroll closes the list
  await input.click();
  await input.pressSequentially(option.slice(0, 12));
  await take(page.getByRole("option", { name: option, exact: true }));
}

/** Out of a list that opens while typing, once it stands still. A click that has to be tried again
 * scrolls the page first, and a scroll closes the list. */
export async function take(option: Locator): Promise<void> {
  await expect(option).toBeVisible();
  let before = "";
  const still = async () => {
    const now = JSON.stringify(await option.boundingBox());
    const same = now !== "null" && now === before;
    before = now;
    return same;
  };
  await expect.poll(still, { intervals: [100] }).toBe(true);
  await option.click();
}

export const row = (page: Page, title: string) =>
  page.getByRole("row").filter({ has: page.getByText(title, { exact: true }) });

export const titleField = (page: Page) => page.getByRole("textbox", { name: "Title", exact: true });

/** Two people in an organization of their own, both looking at one project. */
export async function together(browser: Browser) {
  const [owner, member] = [await visitor(browser), await visitor(browser)];
  await signUp(owner, address("owner"), "Owner Person");
  const org = await createOrganization(owner, unique("Gate"));
  await createProject(owner, "Watched project", true);
  const project = owner.url();
  const email = address("member");
  await passkeyDevice(member);
  await member.goto(await invite(owner, email));
  await finishWithPasskey(member, "Member Person");
  await expect(member.getByRole("heading", { name: "My Work" })).toBeVisible();
  for (const page of [owner, member]) {
    await page.goto(project);
    await expect(page.getByText("Live", { exact: true })).toBeVisible();
  }
  return { owner, member, org, email, project };
}

/** From the project that is open, as a contributor, and back to its tasks. */
export async function addToProject(page: Page, name: string): Promise<void> {
  await page.getByRole("link", { name: "Members", exact: true }).click();
  await choose(page, "Person or team", name);
  await page.getByRole("button", { name: "Add to project" }).click();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toBeVisible();
  await page.getByRole("link", { name: "Tasks", exact: true }).click();
}

/** The names there begin with the number of the task. */
export async function waitFor(page: Page, title: string) {
  const input = page.getByRole("combobox", { name: "Task to wait for" });
  const option = page.getByRole("option", { name: new RegExp(`${title}$`) });
  // The panel gets shorter when a change made just before is saved. If that scrolls it, the list
  // closes, and opens again when someone types on
  await expect(async () => {
    await input.click();
    await input.fill("");
    await input.pressSequentially(title);
    await option.click({ timeout: 2_000 });
  }).toPass({ timeout: 15_000 });
}
