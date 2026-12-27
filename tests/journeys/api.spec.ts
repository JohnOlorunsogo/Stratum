import { expect, test } from "@playwright/test";
import {
  address,
  createOrganization,
  createProject,
  pick,
  row,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

test("a key lets a program work until it is ended", async ({ browser, playwright }) => {
  const page = await visitor(browser);
  await signUp(page, address("ines"), "Ines Moss");
  await createOrganization(page, unique("Moss Survey"));
  await createProject(page, "River bank");
  const [, , org, , project] = new URL(page.url()).pathname.split("/");
  const back = page.url();

  await page.getByRole("link", { name: "API keys" }).click();
  await page.getByLabel("Name").fill("Site logger");
  await pick(page, /It can/, "Read and change");
  await noProblems(page, "API keys");
  await page.getByRole("button", { name: "Make key" }).click();
  const secret = await page.getByRole("dialog").getByText(/^stm_/).innerText();
  await noProblems(page, "a new key");
  await page.getByRole("button", { name: "I have kept it" }).click();
  await expect(page.getByText(/^stm_/)).toHaveText(secret.slice(0, 10));

  // A program: no browser, no cookies
  const program = await playwright.request.newContext({
    baseURL: new URL(back).origin,
    extraHTTPHeaders: { authorization: `Bearer ${secret}` },
  });
  const made = await program.post(`/v1/orgs/${org}/tasks`, {
    data: { project_id: project, title: "Water level at noon" },
  });
  expect(made.status()).toBe(201);
  expect((await program.get(`/v1/orgs/${org}/members`)).status()).toBe(200);
  expect((await program.get("/v1/me")).status()).toBe(403);
  await page.goto(back);
  await expect(row(page, "Water level at noon")).toBeVisible();

  await page.getByRole("link", { name: "API keys" }).click();
  await expect(page.getByText(/^Last used/)).toBeVisible();
  await page.getByRole("button", { name: "End Site logger" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "End key" }).click();
  await expect(page.getByText("You have no keys here.")).toBeVisible();
  expect((await program.get(`/v1/orgs/${org}/members`)).status()).toBe(401);
});

test("anyone can read how the API works", async ({ browser }) => {
  const page = await visitor(browser);
  await page.goto("/api");
  await page.getByRole("searchbox", { name: "Find" }).fill("create task");
  await page.getByText("Create Task", { exact: true }).click();
  await expect(page.getByText("POST /v1/orgs/{org_id}/tasks", { exact: true })).toBeVisible();
  await expect(page.getByText(/title string, required/)).toBeVisible();
  await noProblems(page, "the API page");
});
