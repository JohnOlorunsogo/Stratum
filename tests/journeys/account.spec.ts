import { expect, test } from "@playwright/test";
import { sql } from "./database.ts";
import {
  address,
  addTask,
  code,
  createOrganization,
  createProject,
  finishWithPasskey,
  invite,
  keepCodes,
  letter,
  passkeyDevice,
  readable,
  row,
  signUp,
  take,
  unique,
  visitor,
} from "./people.ts";

test("a stranger signs up, starts an organization and adds a first task", async ({ browser }) => {
  const page = await visitor(browser);
  await signUp(page, address("mira"), "Mira Holm");
  await createOrganization(page, unique("Holm Studio"));
  await createProject(page, "Garden pavilion");
  await addTask(page, "Measure the site");
  // Out, and back in with the passkey
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.getByRole("button", { name: "Use a passkey" }).click();
  // The first screen is their own work. Whoever adds a task has it until they give it to someone
  await expect(page.getByRole("heading", { name: "My Work" })).toBeVisible();
  // It is also in the list of what happened, beside it
  await page.getByRole("link", { name: "Measure the site" }).first().click();
  await expect(row(page, "Measure the site")).toBeVisible();
  await page.getByRole("link", { name: "Audit log" }).click();
  for (const action of ["Organization created", "Signed in", "Session ended"]) {
    await expect(page.locator(".list .title", { hasText: action }).first()).toBeVisible();
  }
});

test("an invited colleague lands in the organization and sees work live", async ({ browser }) => {
  const [owner, guest] = [await visitor(browser), await visitor(browser)];
  await signUp(owner, address("noor"), "Noor Aziz");
  await createOrganization(owner, unique("Aziz and Co"));
  await createProject(owner, "Shop fit-out", true);
  const project = owner.url();
  const link = await invite(owner, address("tom"));
  await owner.goto(project);

  await passkeyDevice(guest);
  await guest.goto(link);
  await expect(guest.getByText("You are joining Aziz and Co", { exact: false })).toBeVisible();
  // The token does not stay in the address or the history
  expect(new URL(guest.url()).hash).toBe("");
  await finishWithPasskey(guest, "Tom Bakker");
  await expect(guest.getByRole("heading", { name: "No projects yet" })).toBeVisible();
  // Not on a project yet, but this one is open to the whole organization
  await guest.getByRole("link", { name: "See all projects" }).click();
  await guest.getByRole("table").getByRole("link", { name: "Shop fit-out" }).click();
  await expect(guest.getByRole("heading", { name: "Shop fit-out" })).toBeVisible();
  await expect(guest.getByText("Live", { exact: true })).toBeVisible();
  await addTask(owner, "Order the counters");
  await expect(row(guest, "Order the counters")).toBeVisible();
  // The link worked once
  await guest.goto(link);
  await guest.reload();
  await expect(guest.getByRole("heading", { name: "This link no longer works" })).toBeVisible();
});

test("a password always needs a code, and a recovery code gets you back in", async ({
  browser,
}) => {
  test.setTimeout(90_000);
  const page = await visitor(browser);
  const email = address("lena");
  const password = "four words nobody would guess";
  await page.goto("/sign-up");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Email me a link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  await page.goto(await letter(email, "Finish creating"));
  await page.getByLabel("Your name").fill("Lena Fischer");
  await page.getByLabel("New password").fill("too short");
  await page.getByRole("button", { name: "Use a password instead" }).click();
  await expect(page.getByRole("alert")).toContainText("15");
  await page.getByLabel("New password").fill(password);
  await page.getByRole("button", { name: "Use a password instead" }).click();
  await expect(page.getByRole("heading", { name: "Add your authenticator app" })).toBeVisible();
  const secret = readable(await page.locator(".secret").innerText());
  await page.getByLabel("Code from the app").fill(code(secret));
  await page.getByRole("button", { name: "Check code" }).click();
  const codes = await keepCodes(page);
  await expect(page.getByRole("heading", { name: "Your organizations" })).toBeVisible();

  // The phone is gone: a recovery code instead of the app
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Continue with password" }).click();
  await page.getByLabel("Code").fill(codes[0] as string);
  await page.getByRole("button", { name: "Check code" }).click();
  await expect(page.getByRole("heading", { name: "Your organizations" })).toBeVisible();

  // The password is forgotten too: email and another recovery code
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Can’t sign in?" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Email me a link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  await page.goto(await letter(email, "Get back into"));
  await page.getByLabel("Code").fill(codes[0] as string);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("did not work");
  await page.getByLabel("Code").fill(codes[1] as string);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await passkeyDevice(page);
  await page.getByRole("button", { name: "Create a passkey" }).click();
  await expect(
    page
      .getByRole("heading", { name: "Keep your recovery codes" })
      .or(page.getByRole("heading", { name: "Your organizations" })),
  ).toBeVisible();
});

test("an old or weak session is asked for more before a sensitive change", async ({ browser }) => {
  const page = await visitor(browser);
  const email = address("ravi");
  await signUp(page, email, "Ravi Menon");
  await createOrganization(page, unique("Menon Works"));
  const session = (change: string) =>
    sql(
      `UPDATE identity.session SET ${change} WHERE user_id =
       (SELECT id FROM identity.user_account WHERE email = '${email}')`,
    );
  const ask = page.getByRole("dialog", { name: "Confirm it is you" });

  // Signed in a while ago: inviting an administrator needs a fresh check
  session("confirmed_at = now() - interval '11 minutes'");
  await page.getByRole("link", { name: "People" }).click();
  const invited = address("ana");
  await page.getByLabel("Email").fill(invited);
  await page.getByRole("button", { name: /Role/ }).last().click();
  await take(page.getByRole("option", { name: "Administrator" }));
  await page.getByRole("button", { name: "Send invitation" }).click();
  await expect(ask).toContainText("from the last 10 minutes");
  await ask.getByRole("button", { name: "Use a passkey" }).click();
  await expect(page.getByText(`Invitation sent to ${invited}`)).toBeVisible();

  // Signed in with one factor, as through Google: changing how you sign in needs the second
  session("strong = false");
  await page.goto("/account");
  await page.getByRole("button", { name: "Make new codes" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Make new codes" }).click();
  await expect(ask).toContainText("needs your second factor");
  await ask.getByRole("button", { name: "Use a passkey" }).click();
  await keepCodes(page);
});

test("an administrator resets someone who lost everything", async ({ browser }) => {
  const [owner, lost, back] = [
    await visitor(browser),
    await visitor(browser),
    await visitor(browser),
  ];
  await signUp(owner, address("iris"), "Iris Vale");
  await createOrganization(owner, unique("Vale Partners"));
  await createProject(owner, "Annual report", true);
  const email = address("sam");
  await passkeyDevice(lost);
  await lost.goto(await invite(owner, email));
  await finishWithPasskey(lost, "Sam Reed");
  await expect(lost.getByRole("heading", { name: "My Work" })).toBeVisible();

  await owner.reload();
  await owner.getByRole("button", { name: "Manage Sam Reed" }).click();
  await owner.getByRole("button", { name: "Reset their sign-in" }).click();
  await owner.getByRole("button", { name: "Reset their sign-in" }).click();
  await expect(owner.getByRole("dialog")).toHaveCount(0);
  // Nothing changes until the person themself confirms by email
  await lost.reload();
  await expect(lost.getByRole("heading", { name: "My Work" })).toBeVisible();

  await passkeyDevice(back);
  await back.goto(await letter(email, "Set up your Stratum sign-in again"));
  await expect(back.getByText("ends all your sessions", { exact: false })).toBeVisible();
  await back.getByRole("button", { name: "Create a passkey" }).click();
  await keepCodes(back);
  await expect(back.getByRole("heading", { name: "My Work" })).toBeVisible();
  // The old session is over, on its open screen too
  await expect(lost.getByRole("heading", { name: "Sign in" })).toBeVisible({ timeout: 15_000 });
});

test("people with the organization's email domain can ask to join", async ({ browser }) => {
  const [owner, colleague] = [await visitor(browser), await visitor(browser)];
  const domain = `d${crypto.randomUUID().slice(0, 8)}.test`;
  await signUp(owner, address("olga", domain), "Olga Brandt");
  const org = await createOrganization(owner, unique("Brandt"));
  await owner.getByRole("link", { name: "Settings" }).click();
  await owner.getByLabel("Domain", { exact: true }).fill(domain);
  await owner.getByRole("button", { name: "Add domain" }).click();
  await expect(owner.getByText("Not proven yet")).toBeVisible();
  await owner.getByRole("button", { name: "Check the record" }).click();
  await expect(owner.getByRole("alert")).toBeVisible();
  // No journey can publish a DNS record. The check itself is tested in Core.
  sql(`UPDATE identity.domain SET verified_at = now(), checked_at = now() WHERE org_id = '${org}'`);
  await owner.reload();
  await owner.getByRole("button", { name: /People with an address/ }).click();
  await take(owner.getByRole("option", { name: "Can ask to join" }));
  await expect(owner.getByRole("button", { name: /People with an address/ })).toContainText(
    "Can ask to join",
  );

  await signUp(colleague, address("piet", domain), "Piet Jansen");
  await colleague.getByRole("button", { name: /Ask to join/ }).click();
  await expect(colleague.getByText("Waiting for an administrator to agree")).toBeVisible();
  await owner.getByRole("link", { name: "People" }).click();
  await owner.getByRole("button", { name: "Let Piet Jansen in" }).click();
  await expect(owner.getByRole("button", { name: "Manage Piet Jansen" })).toBeVisible();
  await colleague.reload();
  await colleague
    .getByRole("link", { name: /^Brandt/ })
    .first()
    .click();
  await expect(colleague.getByRole("heading", { name: "No projects yet" })).toBeVisible();
});
