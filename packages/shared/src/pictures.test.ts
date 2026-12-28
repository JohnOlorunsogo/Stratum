import type { PersonPicture } from "@stratum/api-client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { keepPictures } from "./pictures.ts";

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

const settle = () => vi.advanceTimersByTimeAsync(1);

it("asks once for everyone who is on screen", async () => {
  const load = vi.fn(
    async (_: string, ids: string[]): Promise<PersonPicture[]> =>
      ids.filter((id) => id !== "ben").map((user_id) => ({ user_id, picture: `of ${user_id}` })),
  );
  const kept = keepPictures(load);
  for (const id of ["ada", "ben", "ada", "cleo"]) kept.want("org", id);
  expect(kept.of("org", "ada")).toBeNull();
  await settle();
  expect(load.mock.calls).toEqual([["org", ["ada", "ben", "cleo"]]]);
  expect(kept.of("org", "ada")).toBe("of ada");
  expect(kept.of("org", "ben")).toBeNull();
  // Someone without one is not asked about each time they show
  kept.want("org", "ben");
  await settle();
  expect(load).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(5 * 60_000);
  kept.want("org", "ada");
  await settle();
  expect(load).toHaveBeenCalledTimes(2);
});

it("never asks for more than the server answers at once", async () => {
  const load = vi.fn(async () => []);
  const kept = keepPictures(load);
  for (let i = 0; i < 120; i++) kept.want("org", `person ${i}`);
  await settle();
  expect(load.mock.calls.map((c: unknown[]) => (c[1] as string[]).length)).toEqual([50, 50, 20]);
});

it("keeps what it had when asking goes wrong, and tries again later", async () => {
  const load = vi
    .fn<(org: string, ids: string[]) => Promise<PersonPicture[]>>()
    .mockResolvedValueOnce([{ user_id: "ada", picture: "first" }])
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce([{ user_id: "ada", picture: "second" }]);
  const kept = keepPictures(load);
  kept.want("org", "ada");
  await vi.advanceTimersByTimeAsync(5 * 60_000 + 10);
  kept.want("org", "ada");
  await settle();
  expect(kept.of("org", "ada")).toBe("first");
  await vi.advanceTimersByTimeAsync(30_000);
  kept.want("org", "ada");
  await settle();
  expect(kept.of("org", "ada")).toBe("second");
});

it("shows a change at once, and forgets everything when they sign out", async () => {
  let answer: (found: PersonPicture[]) => void = () => undefined;
  const kept = keepPictures(() => new Promise((done) => (answer = done)));
  const told = vi.fn();
  kept.subscribe(told);
  kept.want("org", "ada");
  await settle();
  answer([{ user_id: "ada", picture: "old" }]);
  await settle();
  kept.changed("ada", "new");
  expect(kept.of("org", "ada")).toBe("new");
  expect(told).toHaveBeenCalledTimes(2);
  kept.want("org", "ben");
  await settle();
  kept.forget();
  answer([{ user_id: "ben", picture: "late" }]);
  await settle();
  expect(kept.of("org", "ada")).toBeNull();
  expect(kept.of("org", "ben")).toBeNull();
});
