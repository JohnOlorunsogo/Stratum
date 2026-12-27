/** Weeks as plain dates, such as 2026-03-09. A week begins on Monday. */

export function plusDays(day: string, n: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + n);
  return date.toISOString().slice(0, 10);
}

export const mondayOf = (day: string) =>
  plusDays(day, -((new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7));

/** True for a real date that is a Monday. An address can hold anything. */
export function isMonday(day: unknown): day is string {
  if (typeof day !== "string" || !/^20\d\d-\d\d-\d\d$/.test(day)) return false;
  const date = new Date(`${day}T00:00:00Z`);
  return (
    !Number.isNaN(date.getTime()) &&
    date.toISOString().slice(0, 10) === day &&
    date.getUTCDay() === 1
  );
}

/** How long a timer has run, in seconds. A clock that is a little off never shows less than none. */
export const ranFor = (started: string, now: number) =>
  Math.max(0, Math.floor((now - Date.parse(started)) / 1000));

/** From here on the server asks how long it really was. */
export const LONG = 10 * 3600;
