/** CLI-1, PRJ-1 and PRJ-6: from a client to a project and how it is going. */
import { expect, test } from "@playwright/test";
import { ADA, BEN, choose, createProject, open, pick, unique } from "./people.ts";

test("a client gets a project, and everyone reads how it is going", async ({ browser }) => {
  const [ada, ben] = [await open(browser, ADA), await open(browser, BEN)];
  const [client, project] = [unique("Acme"), unique("Acme site")];

  // Any member can add a client
  await ben.getByRole("link", { name: "Clients", exact: true }).click();
  await ben.getByRole("button", { name: "New client" }).click();
  await ben.getByLabel("Name", { exact: true }).fill(client);
  await choose(ben, "Currency", "EUR Euro");
  await ben.getByLabel("Contact name").fill("Jo Doe");
  await ben.getByLabel("Email").fill("jo@acme.test");
  await ben.getByRole("button", { name: "Add client" }).click();
  await expect(ben.getByRole("heading", { name: client })).toBeVisible();
  await expect(ben.getByRole("link", { name: "jo@acme.test" })).toBeVisible();
  await expect(ben.getByRole("button", { name: "Change client" })).toHaveCount(0);

  await createProject(ada, project, true);
  const overview = `${ada.url()}/overview`;
  await ada.goto(overview);
  await ben.goto(overview);
  await choose(ada, "Client", client);
  await ada.getByLabel("Description").fill("A new site.\nIn two languages.");
  await pick(ada, /^Planned Status/, "On hold");
  await ada.getByLabel("Due").fill("2031-05-20");
  await ada.getByRole("button", { name: "Save details" }).click();
  await expect(ada.getByText("Saved", { exact: true })).toBeVisible();
  await expect(ben.getByRole("link", { name: client })).toBeVisible();
  await expect(ben.getByText("On hold")).toBeVisible();

  await pick(ada, /The project is/, "At risk");
  await ada.getByLabel("Why").fill("The texts are late");
  await ada.getByRole("button", { name: "Post update" }).click();
  const said = ben.getByRole("list", { name: "Status updates" });
  await expect(said).toContainText("The texts are late");
  await expect(said).toContainText("At risk");

  await ben.getByRole("link", { name: "All projects" }).click();
  await ben.getByLabel("Find a project").fill(project);
  const line = ben.getByRole("row", { name: new RegExp(project) });
  await expect(line).toContainText("At risk");
  await expect(line).toContainText(client);
});

test("two leads change one project without losing anything", async ({ browser }) => {
  const [one, two] = [await open(browser, ADA), await open(browser, ADA)];
  const name = unique("Shared");
  await createProject(one, name);
  const overview = `${one.url()}/overview`;
  for (const page of [one, two]) {
    await page.goto(overview);
    await expect(page.getByText("Live", { exact: true })).toBeVisible();
  }
  const saved = (page: typeof one) => page.getByText("Saved", { exact: true });
  // Both start from the same version. Different fields: both stand
  await two.getByLabel("Description").fill("From two");
  await one.getByLabel("Name", { exact: true }).fill(`${name} A`);
  await one.getByRole("button", { name: "Save details" }).click();
  await expect(saved(one)).toBeVisible();
  await two.getByRole("button", { name: "Save details" }).click();
  await expect(saved(two)).toBeVisible();
  await expect(one.getByLabel("Description")).toHaveValue("From two");
  await expect(two.getByLabel("Name", { exact: true })).toHaveValue(`${name} A`);
  // The same field: the person decides
  await two.getByLabel("Name", { exact: true }).fill(`${name} two`);
  await one.getByLabel("Name", { exact: true }).fill(`${name} one`);
  await one.getByRole("button", { name: "Save details" }).click();
  await expect(two.getByRole("heading", { name: `${name} one` })).toBeVisible();
  await two.getByRole("button", { name: "Save details" }).click();
  await expect(two.getByRole("alert")).toContainText("They changed the name");
  await two.getByRole("button", { name: "Use mine" }).click();
  await expect(one.getByRole("heading", { name: `${name} two` })).toBeVisible();
});
