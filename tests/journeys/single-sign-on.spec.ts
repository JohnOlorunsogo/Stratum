import { expect, test } from "@playwright/test";
import { company } from "./company.ts";
import { sql } from "./database.ts";
import {
  address,
  createOrganization,
  finishWithPasskey,
  invite,
  passkeyDevice,
  signUp,
  take,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";
import { samlCompany } from "./saml.ts";

test("a firm connects its own sign-in, and its people come in through it", async ({ browser }) => {
  test.slow();
  const system = await company();
  const domain = `${crypto.randomUUID()}.example`;
  const page = await visitor(browser);
  await signUp(page, address("olga", domain), "Olga Reyes");
  const firm = unique("Reyes Structures");
  const org = await createOrganization(page, firm);
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const section = page.getByRole("region", { name: "Single sign-on" });
  await expect(section.getByText(/^First prove an email domain/)).toBeVisible();

  // A DNS record is beyond a journey
  await page.getByLabel("Domain", { exact: true }).fill(domain);
  await page.getByRole("button", { name: "Add domain" }).click();
  await expect(page.getByRole("region", { name: domain })).toBeVisible();
  sql(
    `UPDATE identity.domain SET verified_at = now(), checked_at = now() WHERE name = '${domain}'`,
  );
  await page.reload();

  await section.getByLabel("Issuer address").fill(system.address);
  await section.getByLabel("Client ID").fill("stratum");
  await section.getByLabel("Client secret").fill(system.secret);
  await noProblems(page, "connecting single sign-on");
  await section.getByRole("button", { name: "Save" }).click();
  await expect(section.getByText("Not yet")).toBeVisible();
  system.who = { sub: "olga", email: `olga@${domain}`, name: "Olga Reyes" };
  await section.getByRole("button", { name: "Try it" }).click();
  await expect(section.getByText(`as olga@${domain}`)).toBeVisible();
  await noProblems(page, "single sign-on");

  // Someone who joined earlier, in their own way
  const link = await invite(page, address("milo"));
  const milo = await visitor(browser);
  await passkeyDevice(milo);
  await milo.goto(link);
  await finishWithPasskey(milo, "Milo Hart");
  await expect(milo.getByRole("heading", { name: "My work" })).toBeVisible();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await section.getByText(/^Members must sign in this way/).click();
  await expect(section.getByRole("checkbox", { name: /^Members must/ })).toBeChecked();
  await milo.goto(`/o/${org}`);
  await expect(milo.getByRole("heading", { name: `Sign in through ${firm}` })).toBeVisible();
  await noProblems(milo, "an organization that asks for its own sign-in");
  system.who = { sub: "milo", email: "milo@elsewhere.example", name: "Milo Hart" };
  await milo.getByRole("button", { name: `Continue through ${firm}` }).click();
  await expect(milo.getByRole("heading", { name: "My work" })).toBeVisible();

  // Someone new, with nothing but their work account
  system.who = { sub: "nia", email: `nia@${domain}`, name: "Nia Cole" };
  const nia = await visitor(browser);
  await nia.goto("/sign-in");
  await nia.getByRole("link", { name: "Sign in through your company" }).click();
  await nia.getByLabel("Work email").fill(system.who.email);
  await noProblems(nia, "finding a company's sign-in");
  await nia.getByRole("button", { name: "Continue" }).click();
  await expect(nia.getByRole("heading", { name: "My work" })).toBeVisible();
  // The company's word does not reach the account itself
  await nia.goto("/account");
  await expect(nia.getByRole("region", { name: "Ways to sign in" })).toHaveCount(0);
  const ask = nia.getByRole("region", { name: "Open the rest" });
  await ask.getByRole("button", { name: "Email me a link" }).click();
  await expect(ask.getByText(`On its way to ${system.who.email}`)).toBeVisible();
  await noProblems(nia, "no way of one's own");

  // The owner keeps their own way in
  await page.goto(`/o/${org}`);
  await expect(page.getByRole("heading", { name: "My work" })).toBeVisible();
  system.close();
});

test("a firm whose sign-in speaks SAML", async ({ browser }) => {
  const system = await samlCompany();
  const domain = `${crypto.randomUUID()}.example`;
  const page = await visitor(browser);
  await signUp(page, address("orla", domain), "Orla Finn");
  const org = await createOrganization(page, unique("Finn Surveys"));
  sql(
    `INSERT INTO identity.domain (org_id, name, verified_at, checked_at)
     VALUES ('${org}', '${domain}', now(), now())`,
  );
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const section = page.getByRole("region", { name: "Single sign-on" });
  await section.getByRole("button", { name: /It works with/ }).click();
  await take(page.getByRole("option", { name: "SAML" }));
  await expect(section.getByText("/api/oauth/saml")).toBeVisible();
  const metadata = section.getByLabel("Its metadata");
  await metadata.fill("<html></html>");
  await section.getByRole("button", { name: "Save" }).click();
  await expect(section.getByText(/^That is not the metadata of a SAML/)).toBeVisible();
  await noProblems(page, "connecting a SAML system");
  await metadata.fill(system.metadata);
  await section.getByRole("button", { name: "Save" }).click();
  await expect(section.getByText(system.entity)).toBeVisible();
  system.who = { sub: "orla", email: `orla@${domain}`, firstName: "Orla", lastName: "Finn" };
  await section.getByRole("button", { name: "Try it" }).click();
  await expect(section.getByText(`as orla@${domain}`)).toBeVisible();
  await noProblems(page, "a connected SAML system");

  system.who = { sub: "ned", email: `ned@${domain}`, firstName: "Ned", lastName: "Price" };
  const ned = await visitor(browser);
  await ned.goto("/single-sign-on");
  await ned.getByLabel("Work email").fill(system.who.email);
  await ned.getByRole("button", { name: "Continue" }).click();
  await expect(ned.getByRole("heading", { name: "My work" })).toBeVisible();
  await ned.goto("/account");
  await expect(ned.getByText("Ned Price").first()).toBeVisible();
  system.close();
});
