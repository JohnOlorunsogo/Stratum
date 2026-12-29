/** The Start journey: someone signs up, picks a template, invites the team and has a dated plan.
 *  People get 15 minutes for it. Here it shows that nothing on the way needs help or waiting. */
import type { Page } from "@playwright/test";
import {
  address,
  createOrganization,
  finishWithPasskey,
  invite,
  passkeyDevice,
  pick,
  row,
  signUp,
  titleField,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { expect, test } from "./test.ts";

const SHOTS = process.env.SHOTS;

test("from signing up to a dated plan with a team", async ({ browser }) => {
  test.slow();
  const began = Date.now();
  const [lead, designer] = [await visitor(browser), await visitor(browser)];
  const shot = async (page: Page, name: string) => {
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
  };
  await signUp(lead, address("lead"), "Lena Lead");
  await createOrganization(lead, "Small studio");
  const link = await invite(lead, address("designer"));
  await passkeyDevice(designer);
  await designer.goto(link);
  await finishWithPasskey(designer, "Dora Designer");

  await lead.getByRole("link", { name: "Templates" }).click();
  await expect(lead.getByRole("heading", { name: "None of your own yet" })).toBeVisible();
  await noProblems(lead, "templates before there are any");
  await shot(lead, "templates-none");
  await lead.getByRole("searchbox", { name: "Find a template" }).fill("homepage");
  await lead.getByRole("link", { name: "Start a project from New website" }).click();
  await expect(lead.getByRole("status").filter({ hasText: "23 tasks" })).toContainText("4 roles");
  await lead.getByLabel("Project name").fill("Harvest");
  await lead.getByLabel("Start", { exact: true }).fill("2031-03-03");
  await pick(lead, /^.*Project lead, 6 tasks/, "Lena Lead (you)");
  await pick(lead, /Designer, 4 tasks/, "Dora Designer");
  await noProblems(lead, "a project from a starter plan");
  await shot(lead, "start-form");
  await lead.getByRole("button", { name: "Create project" }).click();
  await expect(lead.getByRole("heading", { name: "Harvest" })).toBeVisible();
  const plan = lead.getByRole("grid", { name: "Plan" });
  await expect(plan.getByRole("button", { name: /^H\w*-2: Mar 3/ })).toBeVisible();
  await expect(lead.getByText(/^Ends/)).toContainText("Apr 25, 2031");
  expect(Date.now() - began).toBeLessThan(15 * 60_000);
  await shot(lead, "start-plan");

  // The designer sees what to do, and what still has to wait, the moment it can begin
  await designer.getByRole("link", { name: "My Work" }).click();
  const work = (title: string) =>
    designer.getByRole("main").getByRole("link").filter({ hasText: title });
  const interviews = work("Interview users and stakeholders");
  await expect(interviews).toContainText(/Waits for H\w*-2 Kickoff with the client/);
  await noProblems(designer, "My Work with waiting tasks");
  await shot(designer, "my-work-waits");
  await lead.getByRole("link", { name: "List", exact: true }).click();
  await row(lead, "Kickoff with the client").click();
  await expect(titleField(lead)).toHaveValue("Kickoff with the client");
  await pick(lead, /Status/, "Done");
  await expect(interviews).not.toContainText("Waits for");
  // And comes first now
  await expect(designer.getByRole("main").getByRole("listitem").first()).toContainText(
    "Interview users",
  );
});
