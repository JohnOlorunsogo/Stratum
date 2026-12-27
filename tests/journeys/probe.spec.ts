import { execFileSync } from "node:child_process";
import { chmodSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import {
  address,
  addTask,
  code,
  createOrganization,
  createProject,
  keepCodes,
  letter,
  readable,
  unique,
  visitor,
  written,
} from "./people.ts";
import { noProblems } from "./rules.ts";

const PROBE = join(import.meta.dirname, "../../infra/probe/probe.py");

test("the outside check uses the app, writes when it fails, and shows it", async ({
  browser,
  baseURL,
}) => {
  test.setTimeout(120_000);
  const page = await visitor(browser);
  const email = address("probe");
  const password = "nothing but a program types this";
  await page.goto("/sign-up");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Email me a link" }).click();
  await page.goto(await letter(email, "Finish creating"));
  await page.getByLabel("Your name").fill("Outside check");
  await page.getByLabel("New password").fill(password);
  await page.getByRole("button", { name: "Use a password instead" }).click();
  const secret = await page.locator(".secret").innerText();
  await page.getByLabel("Code from the app").fill(code(readable(secret)));
  await page.getByRole("button", { name: "Check code" }).click();
  await keepCodes(page);
  await createOrganization(page, unique("Outside check"));
  await createProject(page, "Checked every minute");
  await addTask(page, "Changed every minute");

  const folder = mkdtempSync(join(tmpdir(), "probe-"));
  const settings = join(folder, "settings.json");
  const told = address("woken");
  /** One round against `url`. It answers with 1 when something does not work. */
  const round = (url: string): string => {
    writeFileSync(
      settings,
      JSON.stringify({
        url,
        email,
        password,
        app_secret: secret,
        smtp: "smtp://127.0.0.1:51025",
        from: "status@stratum.test",
        to: told,
        place: "here",
        folder,
      }),
    );
    chmodSync(settings, 0o600);
    try {
      return execFileSync("python3", ["-I", PROBE, settings, "once"], { encoding: "utf8" });
    } catch (e) {
      return (e as { stdout: string }).stdout;
    }
  };
  const works =
    "Sign in: works\nOpen projects and tasks: works\nEdit tasks: works\nLog time: works\n";
  // The code used to sign up works once, so the first round needs the next one
  await page.waitForTimeout(30_000 - (Date.now() % 30_000) + 500);
  expect(round(baseURL as string)).toBe(works);
  const status = await visitor(browser);
  await status.goto(`file://${folder}/index.html`);
  await expect(status.getByRole("heading", { name: "Everything works" })).toBeVisible();
  await noProblems(status, "status page");

  // One failure is not told, two in a row are
  expect(round("http://127.0.0.1:9")).toContain("Sign in: POST /v1/auth/password: ");
  await status.reload();
  await expect(status.getByRole("heading", { name: "Everything works" })).toBeVisible();
  round("http://127.0.0.1:9");
  expect(await written(told, "does not work")).toContain("Edit tasks: ");
  await status.reload();
  await expect(status.getByRole("heading", { name: "Stratum does not work" })).toBeVisible();
  await noProblems(status, "status page");
  if (process.env.PIC) await status.screenshot({ path: process.env.PIC });
  // Nothing on the public page says who checks, or how
  const shown = readFileSync(join(folder, "index.html"), "utf8");
  expect(shown).not.toContain(email);
  expect(shown).not.toContain("127.0.0.1");

  await page.waitForTimeout(30_000 - (Date.now() % 30_000) + 500);
  expect(round(baseURL as string)).toBe(works);
  expect(await written(told, "works again")).toContain("Sign in, since ");
});
