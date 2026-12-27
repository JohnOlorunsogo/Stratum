import { createHash, randomBytes } from "node:crypto";
import { expect, test } from "@playwright/test";
import { address, signUp, visitor } from "./people.ts";
import { noProblems } from "./rules.ts";

/** The part of signing in to the phone app that our own page does. The app itself is played here. */
test("signing the phone app in, and ending it from the account page", async ({ browser }) => {
  const page = await visitor(browser, { viewport: { width: 375, height: 812 } });
  const email = address("phoebe");
  await signUp(page, email, "Phoebe Lund");

  // The app keeps the one, and opens the page with the other
  const verifier = randomBytes(32).toString("hex");
  const challenge = createHash("sha256").update(verifier).digest("base64url");
  await page.goto(`/phone?challenge=${challenge}&state=mine`);
  await expect(page.getByRole("heading", { name: "Sign in to the app" })).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();
  await noProblems(page, "signing the app in");
  // Nothing happens before the person says so
  const allowed = page.waitForResponse("**/v1/auth/phone-codes");
  await page.getByRole("button", { name: "Continue in the app" }).click();
  await allowed;
  const link = new URL(
    (await page.getByRole("link", { name: "open it here" }).getAttribute("href")) as string,
  );
  expect([link.protocol, link.host]).toEqual(["stratum:", "signed-in"]);
  expect(link.searchParams.get("state")).toBe("mine");

  const app = (await visitor(browser)).request;
  const code = link.searchParams.get("code");
  const ask = (body: object) =>
    app.post("/v1/auth/phone-sessions", {
      data: body,
      headers: { "user-agent": "Stratum/1.0.0 (iPhone; iOS 27.1)" },
    });
  // Another app that caught the link cannot use it
  expect((await ask({ code, verifier: randomBytes(32).toString("hex") })).status()).toBe(401);
  const reply = await ask({ code, verifier });
  expect(reply.status()).toBe(201);
  const { access } = await reply.json();
  const me = () => app.get("/v1/me", { headers: { authorization: `Bearer ${access}` } });
  expect((await (await me()).json()).user.email).toBe(email);

  // Lost the phone: its session ends from here
  await page.goto("/account");
  const phone = page.getByRole("listitem").filter({ hasText: "Stratum app on iPhone" });
  await phone.getByRole("button").click();
  await expect(phone).toHaveCount(0);
  await expect.poll(async () => (await me()).status(), { timeout: 5_000 }).toBe(401);
});

test("signing in only for the app leaves nothing open in the browser", async ({ browser }) => {
  const page = await visitor(browser);
  const email = address("only");
  await signUp(page, email, "Only Vik");
  const verifier = randomBytes(32).toString("hex");
  const challenge = createHash("sha256").update(verifier).digest("base64url");
  await page.request.post("/v1/auth/sign-out");
  await page.goto(`/phone?challenge=${challenge}&state=mine`);
  await page.getByRole("button", { name: "Use a passkey" }).click();
  await page.getByRole("button", { name: "Continue in the app" }).click();
  const back = page.getByRole("link", { name: "open it here" });
  const link = new URL((await back.getAttribute("href")) as string);
  // Until the app has a session of its own, the page can still be used
  expect((await page.request.get("/v1/me")).status()).toBe(200);
  const app = (await visitor(browser)).request;
  const reply = await app.post("/v1/auth/phone-sessions", {
    data: { code: link.searchParams.get("code"), verifier },
  });
  expect(reply.status()).toBe(201);
  await expect.poll(async () => (await page.request.get("/v1/me")).status()).toBe(401);
});

test("opened by itself, the page for the app says where to start", async ({ browser }) => {
  const page = await visitor(browser);
  await signUp(page, address("solo"), "Solo Berg");
  await page.goto("/phone");
  await expect(page.getByRole("heading", { name: "Open this from the app" })).toBeVisible();
});
