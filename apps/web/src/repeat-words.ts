/** How a task repeats, in words. */
import type { Repeat } from "@stratum/api-client";

export type Rule = Pick<Repeat, "unit" | "every" | "weekdays" | "until">;

export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
] as const;

const EACH = { day: "working day", week: "week", month: "month" } as const;
const DAY = new Intl.DateTimeFormat("en", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

/** "Every 2 weeks on Monday and Thursday, until Mar 3, 2027" */
export function sayRule({ unit, every, weekdays, until }: Rule): string {
  const often = every === 1 ? `Every ${EACH[unit]}` : `Every ${every} ${EACH[unit]}s`;
  const names = weekdays.map((d) => WEEKDAYS[d]);
  const last = names.pop();
  const on = !last ? "" : ` on ${names.length > 0 ? `${names.join(", ")} and ${last}` : last}`;
  return `${often}${on}${until ? `, until ${DAY.format(new Date(until))}` : ""}`;
}

/** 0 for Monday */
export const weekdayOf = (date: string): number => (new Date(date).getUTCDay() + 6) % 7;
