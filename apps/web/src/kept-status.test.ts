// @vitest-environment jsdom
import { beforeEach, expect, test, vi } from "vitest";
import { forgetStatuses, keepStatus, NOTHING, readStatus } from "./kept-status.ts";

const written = { health: "at_risk", reason: "The ground is soft.", drafted: "run" } as const;

beforeEach(() => forgetStatuses());

test("a status that was begun is there again, for that person and project alone", () => {
  keepStatus("ada project", written);
  expect(readStatus("ada project")).toEqual(written);
  expect(readStatus("ben project")).toEqual(NOTHING);
  expect(readStatus("ada other")).toEqual(NOTHING);
});

test("it outlives a reload", async () => {
  keepStatus("ada project", written);
  vi.resetModules();
  const again = await import("./kept-status.ts");
  expect(again.readStatus("ada project")).toEqual(written);
});

test("nothing is left once it is posted, or the person signs out", () => {
  keepStatus("ada project", written);
  keepStatus("ada project", NOTHING);
  expect(sessionStorage.length).toBe(0);
  sessionStorage.setItem("other", "stays");
  keepStatus("ada project", written);
  keepStatus("ada second", written);
  forgetStatuses();
  expect(readStatus("ada project")).toEqual(NOTHING);
  expect(Object.keys(sessionStorage)).toEqual(["other"]);
  sessionStorage.clear();
});

test("a choice without words is kept too", () => {
  keepStatus("ada project", { ...NOTHING, health: "off_track" });
  expect(readStatus("ada project").health).toBe("off_track");
});

test("what cannot be read is as good as nothing", async () => {
  for (const odd of [
    "{",
    "null",
    "[]",
    '{"health":"odd","reason":"a","drafted":null}',
    '{"reason":1}',
  ]) {
    sessionStorage.setItem("status ada project", odd);
    expect(readStatus("ada project"), odd).toEqual(NOTHING);
  }
});

test("a browser that stores nothing still has it until the page is left", () => {
  const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full", "QuotaExceededError");
  });
  keepStatus("ada project", written);
  expect(readStatus("ada project")).toEqual(written);
  full.mockRestore();
});
