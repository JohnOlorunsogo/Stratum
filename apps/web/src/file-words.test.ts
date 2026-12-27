import { expect, test } from "vitest";
import { sayCheck, saySize, sayState } from "./file-words.ts";

test("sizes read like in the systems people use", () => {
  const said = [1, 999, 1000, 1500, 9_960, 24_800, 999_600, 5_368_709_120].map(saySize);
  expect(said).toEqual([
    "1 byte",
    "999 bytes",
    "1 KB",
    "1.5 KB",
    "10 KB",
    "25 KB",
    "1 MB",
    "5.4 GB",
  ]);
});

test("a file says why it cannot be opened, and nothing when it can", () => {
  expect(sayState({ state: "ready", blocked_for: null })).toBeNull();
  expect(sayState({ state: "scanning", blocked_for: null })).toBe("Being checked for viruses");
  expect(sayState({ state: "blocked", blocked_for: "virus" })).toContain("virus");
  expect(sayCheck("whole")).toBeNull();
  expect(sayCheck("locked")).toContain("password");
});
