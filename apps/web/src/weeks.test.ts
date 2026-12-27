import { expect, test } from "vitest";
import { isMonday, mondayOf, plusDays, ranFor } from "./weeks.ts";

test("a week begins on Monday, also over a new year", () => {
  expect(mondayOf("2026-03-09")).toBe("2026-03-09");
  expect(mondayOf("2026-03-15")).toBe("2026-03-09");
  expect(mondayOf("2027-01-01")).toBe("2026-12-28");
  expect(plusDays("2026-02-28", 1)).toBe("2026-03-01");
});

test("only a real Monday is a week", () => {
  expect(isMonday("2026-03-09")).toBe(true);
  expect(isMonday("2026-03-10")).toBe(false);
  expect(isMonday("2026-02-30")).toBe(false);
  expect(isMonday(undefined)).toBe(false);
});

test("a timer never runs backwards", () => {
  const start = "2026-03-09T08:00:00Z";
  expect(ranFor(start, Date.parse("2026-03-09T09:30:01Z"))).toBe(5401);
  expect(ranFor(start, Date.parse("2026-03-09T07:59:58Z"))).toBe(0);
});
