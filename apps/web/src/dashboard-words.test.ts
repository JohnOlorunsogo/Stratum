import type { BudgetUse, ProjectLine } from "@stratum/api-client";
import { expect, test } from "vitest";
import {
  byCurrency,
  daysSince,
  inOrder,
  needsLook,
  scaleTo,
  share,
  standOf,
  sums,
  whyLook,
} from "./dashboard-words.ts";

const project = (values: Partial<ProjectLine>): ProjectLine => ({
  id: "1",
  name: "Harbor",
  client: null,
  status: "active",
  health: null,
  gone: null,
  tasks: 0,
  tasks_done: 0,
  late: 0,
  waiting: 0,
  ...values,
});
const budget = (values: Partial<BudgetUse>): BudgetUse => ({
  project_id: "1",
  percent: 10,
  currency: "EUR",
  used_minor: 10,
  amount_minor: 100,
  ...values,
});

test("a project that is under way needs news, one that rests does not", () => {
  expect(standOf(project({}))).toBe("no_news");
  expect(needsLook(project({}))).toBe(true);
  expect(standOf(project({ status: "on_hold" }))).toBe("resting");
  expect(needsLook(project({ status: "planned" }))).toBe(false);
  expect(needsLook(project({ health: "on_track" }))).toBe(false);
  // What someone said about it counts, whatever its status
  expect(needsLook(project({ status: "on_hold", health: "off_track" }))).toBe(true);
});

test("trouble comes first, and then what is furthest behind", () => {
  const order = inOrder([
    project({ name: "rests", status: "planned" }),
    project({ name: "fine", health: "on_track", tasks: 10, tasks_done: 6, gone: 50 }),
    project({ name: "fine but behind", health: "on_track", tasks: 10, tasks_done: 1, gone: 50 }),
    project({ name: "no news" }),
    project({ name: "off", health: "off_track" }),
    project({ name: "risky", health: "at_risk" }),
  ]);
  expect(order.map((p) => p.name)).toEqual([
    "off",
    "risky",
    "no news",
    "fine but behind",
    "fine",
    "rests",
  ]);
});

test("one sentence says why", () => {
  const off = project({ health: "off_track", tasks: 100, tasks_done: 46, gone: 78 });
  expect(whyLook(off, budget({ percent: 94 }))).toBe(
    "Harbor is off track: 94% of its budget is used and 46% of its tasks are done.",
  );
  expect(whyLook(off)).toBe(
    "Harbor is off track: 78% of its time is gone and 46% of its tasks are done.",
  );
  expect(whyLook(project({}))).toBe("Nobody has said how Harbor is doing.");
  expect(whyLook(project({ health: "on_track" }))).toBeNull();
  expect(whyLook(undefined)).toBeNull();
});

test("nothing is 100% before all of it is there", () => {
  expect(share(199, 200)).toBe(99);
  expect(share(0, 0)).toBe(0);
});

test("a scale ends on round numbers, at or above the largest", () => {
  expect(scaleTo(0)).toEqual([0, 1]);
  expect(scaleTo(3)).toEqual([0, 1, 2, 3]);
  expect(scaleTo(60)).toEqual([0, 20, 40, 60]);
  expect(scaleTo(76)).toEqual([0, 20, 40, 60, 80]);
  for (const n of [1, 4, 17, 99, 1234]) {
    expect(scaleTo(n).at(-1)).toBeGreaterThanOrEqual(n);
    expect(scaleTo(n).length).toBeLessThanOrEqual(5);
  }
});

test("currencies are never added to each other", () => {
  expect(
    sums([
      budget({ currency: "USD", used_minor: 7, amount_minor: 70 }),
      budget({}),
      budget({ used_minor: 5, amount_minor: 50 }),
      // In hours, or without amounts because only percent is shared
      budget({ currency: null, used_minor: null, amount_minor: null }),
    ]),
  ).toEqual([
    { currency: "EUR", amount: 15, of: 150 },
    { currency: "USD", amount: 7, of: 70 },
  ]);
  const lines = [{ currency: "USD" }, { currency: "EUR" }, { currency: "EUR" }];
  expect(byCurrency(lines).map(([c, l]) => [c, l.length])).toEqual([
    ["EUR", 2],
    ["USD", 1],
  ]);
});

test("days are whole, and never below none", () => {
  const now = Date.parse("2026-12-28T12:00:00Z");
  expect(daysSince("2026-12-27T13:00:00Z", now)).toBe(0);
  expect(daysSince("2026-12-26T11:00:00Z", now)).toBe(2);
  expect(daysSince("2026-12-29T11:00:00Z", now)).toBe(0);
});
