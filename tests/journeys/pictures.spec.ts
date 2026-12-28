/** A person's own picture: added, seen by a colleague, and removed again. */
import { expect, test } from "@playwright/test";
import {
  address,
  createOrganization,
  finishWithPasskey,
  invite,
  passkeyDevice,
  signUp,
  unique,
  visitor,
} from "./people.ts";
import { noProblems } from "./rules.ts";

test("someone adds a picture, and a colleague sees it", async ({ browser }) => {
  const [owner, guest] = [await visitor(browser), await visitor(browser)];
  await signUp(owner, address("ines"), "Ines Moreau");
  await createOrganization(owner, unique("Moreau"));
  const people = `${new URL(owner.url()).pathname.split("/").slice(0, 3).join("/")}/people`;
  const link = await invite(owner, address("otto"));
  await passkeyDevice(guest);
  await guest.goto(link);
  await finishWithPasskey(guest, "Otto Lind");
  await expect(guest.getByRole("heading", { name: "No projects yet" })).toBeVisible();

  await guest.goto("/account");
  const you = guest.locator(".your-picture");
  await expect(you.locator(".face")).toHaveText("OL");
  // By keyboard: the button opens the browser's own way to choose a file
  const choosing = guest.waitForEvent("filechooser");
  await guest.getByRole("button", { name: "Add a picture" }).press("Enter");
  await (await choosing).setFiles({
    name: "notes.png",
    mimeType: "image/png",
    buffer: Buffer.from("Not a picture"),
  });
  await expect(guest.getByRole("alert")).toContainText("could not be read as a picture");

  const drawn = await guest.evaluate(() => {
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [900, 600];
    const draw = canvas.getContext("2d") as CanvasRenderingContext2D;
    draw.fillStyle = "teal";
    draw.fillRect(0, 0, 900, 600);
    return canvas.toDataURL("image/jpeg").split(",")[1] as string;
  });
  const again = guest.waitForEvent("filechooser");
  await guest.getByRole("button", { name: "Add a picture" }).click();
  await (await again).setFiles({
    name: "me.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from(drawn, "base64"),
  });
  await expect(guest.getByRole("status").filter({ hasText: "Your picture is saved" })).toHaveCount(
    1,
  );
  const mine = await you.locator("img").getAttribute("src");
  expect(mine).toMatch(/^data:image\/webp;base64,/);
  // Beside their name in the rail too
  await expect(guest.locator(".rail-me img")).toHaveAttribute("src", mine as string);
  await noProblems(guest, "the account page with a picture");

  await owner.goto(people);
  const row = owner.getByRole("table", { name: "People" }).getByRole("row", { name: /Otto Lind/ });
  await expect(row.locator(".face img")).toHaveAttribute("src", mine as string);
  // Whoever has none keeps their initials
  await expect(owner.getByRole("row", { name: /Ines Moreau/ }).locator(".face")).toHaveText("IM");
  await noProblems(owner, "people with a picture");

  await guest.getByRole("button", { name: "Remove picture" }).click();
  await expect(you.locator(".face")).toHaveText("OL");
  await owner.reload();
  await expect(row.locator(".face")).toHaveText("OL");
});
