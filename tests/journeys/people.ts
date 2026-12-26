import { type Browser, expect, type Page } from "@playwright/test";

/** From services/core/src/core/seed.py. Local only. */
const PASSWORD = "local development only";
export const ADA = "ada@northwind.test"; // leads the project
export const BEN = "ben@northwind.test"; // contributor
export const CLEO = "cleo@northwind.test"; // viewer

type Options = Parameters<Browser["newContext"]>[0];

export async function open(browser: Browser, email: string, options: Options = {}): Promise<Page> {
  const page = await (await browser.newContext(options)).newPage();
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Harbor website" })).toBeVisible();
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  return page;
}

export const unique = (words: string) => `${words} ${crypto.randomUUID().slice(0, 8)}`;

export async function addTask(page: Page, title: string): Promise<void> {
  await page.getByLabel("New task title").fill(title);
  await page.getByRole("button", { name: "Add task" }).click();
  await expect(row(page, title)).toBeVisible();
}

export const row = (page: Page, title: string) =>
  page.getByRole("row").filter({ has: page.getByText(title, { exact: true }) });

export const titleField = (page: Page) => page.getByRole("textbox", { name: "Title", exact: true });
