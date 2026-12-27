/** Sorts work by how soon it is due, in the days of the person looking at it, and by whether it can
 * begin. */

export type Horizon = "overdue" | "today" | "week" | "later" | "someday";

/** The Sunday that ends the week of this day. Days are plain dates, such as 2026-03-09. */
export function weekEnd(today: string): string {
  const day = new Date(`${today}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + ((7 - day.getUTCDay()) % 7));
  return day.toISOString().slice(0, 10);
}

export function horizon(due: string | null, today: string): Horizon {
  if (due === null) return "someday";
  if (due < today) return "overdue";
  if (due === today) return "today";
  return due <= weekEnd(today) ? "week" : "later";
}

/** What can be done now comes first, and what waits for others after it. Otherwise as it was. */
export const readyFirst = <T extends { waits_for: unknown[] }>(tasks: T[]): T[] => [
  ...tasks.filter((t) => t.waits_for.length === 0),
  ...tasks.filter((t) => t.waits_for.length > 0),
];
