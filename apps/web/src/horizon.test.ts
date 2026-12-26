import { expect, test } from "vitest";
import { horizon, weekEnd } from "./horizon.ts";

test("a week ends on its Sunday", () => {
  expect(weekEnd("2026-12-21")).toBe("2026-12-27"); // a Monday
  expect(weekEnd("2026-12-27")).toBe("2026-12-27");
  expect(weekEnd("2026-12-28")).toBe("2027-01-03");
});

test("work is sorted by how soon it is due", () => {
  const on = (due: string | null) => horizon(due, "2026-12-23");
  expect(on("2026-12-22")).toBe("overdue");
  expect(on("2026-12-23")).toBe("today");
  expect(on("2026-12-24")).toBe("week");
  expect(on("2026-12-27")).toBe("week");
  expect(on("2026-12-28")).toBe("later");
  expect(on(null)).toBe("someday");
  // On a Sunday nothing is left of the week but today
  expect(horizon("2026-12-28", "2026-12-27")).toBe("later");
});
