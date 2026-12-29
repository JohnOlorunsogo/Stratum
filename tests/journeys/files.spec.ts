/** FIL-1, 2 and 3: files with versions and previews, uploads that go on, and the virus check. */
import { mkdtempSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { Page } from "@playwright/test";
import { ADA, addTask, addToProject, BEN, createProject, open, row, unique } from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

// The harmless sample every scanner knows. Kept apart, so this file itself is not one
const SAMPLE = Buffer.from(
  "WDVPIVAlQEFQWzRcUFpYNTQoUF4pN0NDKTd9JEVJQ0FSLVNUQU5EQVJELUFOVElWSVJVUy1URVNU" +
    "LUZJTEUhJEgrSCo=",
  "base64",
);

/** Two pages with a line on each. */
function pdf(): Buffer {
  const page = (n: number) =>
    `${n} 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents ${n + 2} 0 R>>endobj\n` +
    `${n + 2} 0 obj<</Length 22>>stream\n0 0 0 RG 20 ${n * 20} m 280 ${n * 20} l S\nendstream endobj\n`;
  return Buffer.from(
    "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n" +
      `2 0 obj<</Type/Pages/Count 2/Kids[3 0 R 4 0 R]>>endobj\n${page(3)}${page(4)}` +
      "trailer<</Root 1 0 R>>\n%%EOF",
  );
}
const text = (name: string, content: string) => ({
  name,
  mimeType: "text/plain",
  buffer: Buffer.from(content),
});

async function choose(page: Page, button: string, files: Parameters<Page["setInputFiles"]>[1]) {
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"),
    page.getByRole("button", { name: button, exact: true }).click(),
  ]);
  await chooser.setFiles(files as string);
}
const line = (page: Page, name: string) =>
  page
    .getByRole("list", { name: "Files" })
    .getByRole("listitem")
    .filter({ has: page.getByRole("link", { name, exact: true }) });
const files = (page: Page) =>
  page.getByRole("navigation", { name: "Project" }).getByRole("link", { name: "Files" });
/** Until the check is through. */
const READY = { timeout: 20_000 };

for (const colorScheme of ["light", "dark"] as const) {
  test(`a file with pages, versions and comments, ${colorScheme}`, async ({ browser }) => {
    const ada = await open(browser, ADA, { colorScheme });
    const ben = await open(browser, BEN, { colorScheme });
    await createProject(ada, unique("Drawn"));
    await addToProject(ada, "Ben Okafor");
    await files(ada).click();
    await expect(ada.getByRole("heading", { name: "No files yet" })).toBeVisible();
    await noProblems(ada, "an empty library");
    await ben.goto(ada.url());
    await expect(ben.getByRole("heading", { name: "No files yet" })).toBeVisible();

    await choose(ada, "Add files", [
      { name: "Plan.pdf", mimeType: "application/pdf", buffer: pdf() },
      text("Notes.txt", "one"),
    ]);
    // It shows up on the other screen, and opens there once it was checked
    await expect(line(ben, "Plan.pdf")).toContainText("Ada Lindqvist");
    const download = ben.getByRole("button", { name: "Download Plan.pdf" });
    await expect(download).toBeVisible(READY);
    const [saved] = await Promise.all([ben.waitForEvent("download"), download.click()]);
    expect(saved.suggestedFilename()).toBe("Plan.pdf");
    await noProblems(ada, "the library");

    await ben.getByRole("link", { name: "Plan.pdf" }).click();
    await expect(ben.getByRole("heading", { name: "Plan.pdf" })).toBeFocused();
    await expect(ben.getByRole("img", { name: "Page 2 of Plan.pdf" })).toBeVisible(READY);
    const drawn = await ben
      .getByRole("img", { name: "Page 1 of Plan.pdf" })
      .evaluate((i: HTMLImageElement) => i.decode().then(() => i.naturalWidth));
    expect(drawn).toBeGreaterThan(200);
    await expect(ben.getByRole("button", { name: "Delete" })).toHaveCount(0);
    await ben.getByRole("button", { name: "Write a comment" }).click();
    await ben.getByRole("textbox", { name: "New comment" }).pressSequentially("Line too low");
    await ben.getByRole("button", { name: "Comment to the team" }).click();
    await expect(ben.getByRole("article").filter({ hasText: "Line too low" })).not.toHaveCount(0);
    await noProblems(ben, "one file");

    await ada.getByRole("link", { name: "Plan.pdf" }).click();
    await choose(ada, "Add a version", {
      name: "Plan final.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.concat([pdf(), Buffer.from("\n")]),
    });
    await expect(ada.getByRole("heading", { name: "Plan final.pdf" })).toBeVisible(READY);
    await expect(ben.getByRole("heading", { name: "Plan final.pdf" })).toBeVisible(READY);
    const versions = ben.getByRole("list", { name: "Versions" }).getByRole("listitem");
    await expect(versions).toHaveCount(2);
    await versions.nth(1).getByRole("button", { name: "Show version 1" }).click();
    await expect(versions.nth(1)).toContainText("shown above");
    await expect(ada.getByText("Line too low")).toBeVisible();

    await ada.getByRole("button", { name: "Change", exact: true }).click();
    await ada.getByRole("textbox", { name: "Name" }).fill("Ground floor.pdf");
    await noProblems(ada, "changing a file");
    await ada.getByRole("button", { name: "Save", exact: true }).click();
    await expect(ben.getByRole("heading", { name: "Ground floor.pdf" })).toBeVisible();
    await ada.getByRole("button", { name: "Delete", exact: true }).first().click();
    await ada.getByRole("button", { name: "Delete file" }).click();
    await expect(line(ada, "Notes.txt")).toBeVisible();
    await expect(line(ada, "Ground floor.pdf")).toHaveCount(0);
    await expect(
      ben.getByRole("heading", { name: "This file is not here any more" }),
    ).toBeVisible();

    await ada.getByRole("link", { name: "Activity" }).click();
    const activity = ada.getByRole("list", { name: "Activity" });
    await expect(activity).toContainText("You added a file: Notes.txt");
    await expect(activity).toContainText("You deleted a file");
  });
}

test("an infected file never opens, and says why", async ({ browser }) => {
  const ada = await open(browser, ADA);
  await createProject(ada, unique("Infected"));
  await files(ada).click();
  await choose(ada, "Add files", [
    { name: "Brief.txt", mimeType: "text/plain", buffer: SAMPLE },
    text("Clean.txt", "fine"),
  ]);
  await expect(line(ada, "Brief.txt")).toContainText("a virus was found in it", READY);
  await expect(ada.getByRole("button", { name: "Download Clean.txt" })).toBeVisible(READY);
  await expect(ada.getByRole("button", { name: "Download Brief.txt" })).toHaveCount(0);
  await ada.getByRole("link", { name: "Brief.txt" }).click();
  await expect(ada.getByRole("alert")).toContainText("Nobody can open it");
  await expect(ada.getByRole("button", { name: /^Download/ })).toHaveCount(0);
  await noProblems(ada, "a blocked file");
  // A program is refused before anything is sent
  await ada.getByRole("link", { name: "All files" }).click();
  await choose(ada, "Add files", text("Setup.exe", "x"));
  const tray = ada.getByRole("region", { name: "Uploads" });
  await expect(tray).toContainText("Programs cannot be uploaded");
  await tray.getByRole("button", { name: "Close Setup.exe" }).click();
  await expect(tray.getByText("Setup.exe")).toHaveCount(0);
});

test("a large upload goes on after the connection breaks and after a reload", async ({
  browser,
}) => {
  const ada = await open(browser, ADA);
  await createProject(ada, unique("Large"));
  await files(ada).click();
  const path = join(mkdtempSync(join(tmpdir(), "stratum-")), "Film.mov");
  // Five parts of 16 MiB
  writeFileSync(path, Buffer.alloc(75 * 2 ** 20, "film"));
  utimesSync(path, 1_700_000_000, 1_700_000_000);
  let sent = 0;
  let blocked = false;
  await ada.route(/partNumber=/, async (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    // Two get through, then the connection is gone
    if (blocked || sent >= 2) return route.abort("internetdisconnected");
    sent++;
    return route.continue();
  });
  await choose(ada, "Add files", path);
  const tray = ada.getByRole("region", { name: "Uploads" });
  await expect(tray).toContainText("Film.mov");
  await expect.poll(() => sent).toBe(2);
  await expect(tray.getByRole("progressbar")).toHaveAttribute("aria-valuenow", /[3-6]\d/);
  // Elsewhere in the app it goes on
  await ada.getByRole("link", { name: "Overview" }).click();
  await expect(tray).toContainText("Film.mov");
  await noProblems(ada, "an upload on its way");

  blocked = true;
  ada.on("dialog", (d) => void d.accept());
  await ada.reload();
  await expect(tray).toContainText("Choose the same file to go on");
  await noProblems(ada, "an upload to go on with");
  await choose(ada, "Choose file", text("Film.mov", "another"));
  await expect(tray).toContainText("That is not the same file");
  blocked = false;
  sent = -100;
  await choose(ada, "Choose file", path);
  await expect(tray).toContainText("Uploaded", READY);
  // Only what was missing
  expect(sent).toBe(-97);
  await files(ada).click();
  await expect(line(ada, "Film.mov")).toContainText("79 MB");
  await expect(ada.getByRole("button", { name: "Download Film.mov" })).toBeVisible({
    timeout: 45_000,
  });
});

test("files of a task, on a phone", async ({ browser }) => {
  const ada = await open(browser, ADA, { viewport: { width: 375, height: 800 } });
  await createProject(ada, unique("Pocket"));
  await addTask(ada, "Survey");
  await row(ada, "Survey").click();
  await ada.getByRole("tab", { name: "Files" }).click();
  await choose(ada, "Add files", text("Measures.txt", "3 by 4"));
  await expect(ada.getByRole("button", { name: "Download Measures.txt" })).toBeVisible(READY);
  await noProblems(ada, "files in the task panel");
  await ada.getByRole("button", { name: "Close", exact: true }).first().click();
  await files(ada).click();
  await expect(line(ada, "Measures.txt")).toContainText("Survey");
  await ada.getByRole("textbox", { name: "Find a file" }).fill("nothing like it");
  await expect(ada.getByRole("heading", { name: "No file has this in its name" })).toBeVisible();
  await ada.getByRole("textbox", { name: "Find a file" }).fill("MEAS");
  await expect(line(ada, "Measures.txt")).toBeVisible();
  await noProblems(ada, "the library on a phone");
});
