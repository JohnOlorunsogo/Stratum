import { expect, test } from "vitest";
import {
  arrow,
  dateOf,
  dayOf,
  fitting,
  lastDay,
  marks,
  monthFrom,
  route,
  sameLength,
  sayLate,
  saySpan,
  stripes,
  weekday,
  weeksOf,
  worksOn,
  xOf,
} from "./timeline.ts";

const monday = dayOf("2027-03-01");

test("days are plain numbers, whatever the time zone", () => {
  expect(dateOf(monday)).toBe("2027-03-01");
  expect(weekday(monday)).toBe(0);
  expect(weekday(dayOf("1969-12-31"))).toBe(2);
  expect(dayOf("2027-03-29") - monday).toBe(28);
});

test("a plan opens at the closest zoom that shows all of it", () => {
  expect(fitting([], monday).zoom).toBe("quarter");
  const fit = fitting([monday, monday + 60], monday);
  expect(fit.zoom).toBe("quarter");
  expect(weekday(fit.from)).toBe(0);
  expect(fit.from).toBeLessThan(monday);
  // Longer than any zoom: around today
  const long = fitting([monday, monday + 3_000], monday + 1_000);
  expect(long.zoom).toBe("years");
  expect(long.from).toBeGreaterThan(monday);
});

test("marks never run into each other", () => {
  for (const [days, width] of [
    [42, 900],
    [91, 900],
    [182, 500],
    [364, 300],
    [728, 200],
  ] as const) {
    const scale = { from: monday, days, width };
    const { above, below } = marks(scale);
    for (const [row, room] of [
      [above, 28],
      [below, 14],
    ] as const) {
      expect(row.length).toBeGreaterThan(0);
      const at = row.map((m) => xOf(scale, m.day));
      for (let i = 1; i < at.length; i++)
        expect((at[i] as number) - (at[i - 1] as number)).toBeGreaterThan(room);
    }
  }
});

test("days off are shaded in runs, until they are too narrow to see", () => {
  const works = worksOn({ weekdays: [0, 1, 2, 3, 4], holidays: [{ day: "2027-03-08" }] });
  const scale = { from: monday, days: 14, width: 700 };
  expect(stripes(scale, works)).toEqual([
    { from: monday + 5, days: 3 },
    { from: monday + 12, days: 2 },
  ]);
  expect(stripes({ ...scale, width: 14 }, works)).toEqual([]);
});

test("a bar that was made longer keeps its working days when it moves again", () => {
  const works = worksOn({ weekdays: [0, 1, 2, 3, 4], holidays: [{ day: "2027-03-08" }] });
  const was = { start_on: "2027-03-01", due_on: "2027-03-05" };
  expect(sameLength("2027-03-03", was, works)).toBe("2027-03-10");
  // Wholly on a weekend still takes a day
  expect(sameLength("2027-03-06", { start_on: "2027-03-06", due_on: "2027-03-07" }, works)).toBe(
    "2027-03-09",
  );
});

test("a line between two bars goes straight in, or around", () => {
  const from = { x: 100, y: 19, right: true };
  expect(route(from, { x: 150, y: 57, right: false }, 38)).toBe("M100 19H107V57H146");
  // The second starts before the first ends: by the gap between the rows
  expect(route(from, { x: 60, y: 57, right: false }, 38)).toBe("M100 19H107V38H53V57H56");
  expect(arrow({ x: 60, y: 57, right: false })).toContain("-5");
});

test("dates in words", () => {
  const say = (start_on: string | null, due_on: string | null) => saySpan({ start_on, due_on });
  expect(say(null, null)).toBe("no dates");
  expect(say("2027-03-01", "2027-03-01")).toBe(say(null, "2027-03-01"));
  expect(say("2027-03-01", "2027-03-05")).toContain(" to ");
  expect(sayLate("2027-03-05", "2027-03-05")).toBeNull();
  expect(sayLate("2027-03-05", "2027-03-06")).toBe("1 day later than planned");
  expect(sayLate("2027-03-05", "2027-03-01")).toBe("4 days earlier than planned");
  expect(
    lastDay([
      { start_on: "2027-03-01", due_on: null },
      { start_on: null, due_on: null },
      { start_on: null, due_on: "2027-02-01" },
    ]),
  ).toBe("2027-03-01");
});

test("a month is shown in whole weeks", () => {
  const march = monthFrom(dayOf("2027-03-17"), 0);
  expect(dateOf(march)).toBe("2027-03-01");
  expect(dateOf(monthFrom(march, -3))).toBe("2026-12-01");
  expect(weeksOf(march)).toHaveLength(5);
  // 1 August 2027 is a Sunday
  expect(weeksOf(dayOf("2027-08-01"))).toHaveLength(6);
  expect(
    weeksOf(dayOf("2027-08-01")).every((w) => w.length === 7 && weekday(w[0] ?? 0) === 0),
  ).toBe(true);
});
