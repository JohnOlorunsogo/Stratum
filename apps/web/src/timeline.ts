/** Where days lie on a drawing of time. Days are numbers here, counted from 1 January 1970, so no
 * time zone can move them. */
import { day } from "@stratum/shared/day";

export interface Dates {
  start_on: string | null;
  due_on: string | null;
}
export type Day = number;
export const DAY_MS = 86_400_000;
export const dayOf = (date: string): Day => Math.round(Date.parse(`${date}T00:00:00Z`) / DAY_MS);
export const dateOf = (n: Day): string => new Date(n * DAY_MS).toISOString().slice(0, 10);
/** Monday is 0. */
export const weekday = (n: Day): number => (((n + 3) % 7) + 7) % 7;

export interface Scale {
  /** The first day that shows, and how many do. */
  from: Day;
  days: number;
  /** Pixels in all. */
  width: number;
}
export const xOf = (s: Scale, n: Day): number => ((n - s.from) * s.width) / s.days;

export const ZOOMS = [
  { id: "weeks", text: "6 weeks", days: 42 },
  { id: "quarter", text: "3 months", days: 91 },
  { id: "half", text: "6 months", days: 182 },
  { id: "year", text: "1 year", days: 364 },
  { id: "years", text: "2 years", days: 728 },
] as const;
export type Zoom = (typeof ZOOMS)[number]["id"];
export const daysOf = (zoom: Zoom): number => ZOOMS.find((z) => z.id === zoom)?.days ?? 91;

/** The closest zoom that shows all of a plan, and where it starts. */
export function fitting(dates: Day[], today: Day): { zoom: Zoom; from: Day } {
  if (dates.length === 0) return { zoom: "quarter", from: monday(today - 7) };
  const [first, last] = [Math.min(...dates), Math.max(...dates)];
  const from = monday(first - 3);
  const zoom = ZOOMS.find((z) => from + z.days > last + 3);
  // Too long to show at once: around today, if that is within it
  if (!zoom)
    return { zoom: "years", from: monday(first < today && today < last ? today - 60 : from) };
  return { zoom: zoom.id, from };
}
export const monday = (n: Day): Day => n - weekday(n);

export interface Mark {
  day: Day;
  text: string;
}
const MONTH = new Intl.DateTimeFormat(undefined, { month: "short", timeZone: "UTC" });
const LONG = new Intl.DateTimeFormat(undefined, {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const at = (n: Day) => new Date(n * DAY_MS);

/** Two rows of marks: months or years above, days, weeks or months below, as far apart as there is
 * room for. */
export function marks(s: Scale): { above: Mark[]; below: Mark[] } {
  const each = s.width / s.days;
  const [above, below]: Mark[][] = [[], []];
  const short = each * 30 < 110;
  for (let n = s.from; n < s.from + s.days; n++) {
    const d = at(n);
    const first = d.getUTCDate() === 1;
    const year = String(d.getUTCFullYear());
    if (short ? first && d.getUTCMonth() === 0 : first)
      above?.push({ day: n, text: short ? year : LONG.format(d) });
    // The names of days need 20 pixels, those of Mondays 26 and those of months 34
    if (each >= 20 || (each * 7 >= 26 && weekday(n) === 0))
      below?.push({ day: n, text: String(d.getUTCDate()) });
    else if (each * 7 < 26 && first && (each * 30 >= 34 || d.getUTCMonth() % 3 === 0))
      below?.push({ day: n, text: MONTH.format(d) });
  }
  // What the first part belongs to, unless the next name would run into it
  const next = above?.[0]?.day;
  if (next === undefined || (next - s.from) * each > (short ? 40 : 130))
    above?.unshift({
      day: s.from,
      text: short ? String(at(s.from).getUTCFullYear()) : LONG.format(at(s.from)),
    });
  return { above: above ?? [], below: below ?? [] };
}

/** Runs of days off, to shade. None once a day is too narrow to see. */
export function stripes(s: Scale, works: (n: Day) => boolean): { from: Day; days: number }[] {
  if (s.width / s.days < 3) return [];
  const found: { from: Day; days: number }[] = [];
  for (let n = s.from; n < s.from + s.days; n++) {
    if (works(n)) continue;
    const last = found.at(-1);
    if (last && last.from + last.days === n) last.days++;
    else found.push({ from: n, days: 1 });
  }
  return found;
}

export interface End {
  x: number;
  y: number;
  /** Whether the line leaves, or arrives, on the right of the bar. */
  right: boolean;
}
const OUT = 7;

/** A line between two bars, in straight pieces like on a drawing, that never runs through either. */
export function route(a: End, b: End, row: number): string {
  const [x1, x2] = [a.x + (a.right ? OUT : -OUT), b.x + (b.right ? OUT : -OUT)];
  const into = b.right ? 1 : -1;
  // Straight down and in, when that does not cross the second bar
  const direct = a.right !== b.right ? (a.right ? x1 <= x2 : x1 >= x2) : true;
  if (direct) {
    const x = a.right === b.right ? (a.right ? Math.max(x1, x2) : Math.min(x1, x2)) : x1;
    return `M${n(a.x)} ${n(a.y)}H${n(x)}V${n(b.y)}H${n(b.x + into * 4)}`;
  }
  const between = b.y - Math.sign(b.y - a.y || 1) * (row / 2);
  return `M${n(a.x)} ${n(a.y)}H${n(x1)}V${n(between)}H${n(x2)}V${n(b.y)}H${n(b.x + into * 4)}`;
}
export const arrow = (b: End): string =>
  b.right ? `M${n(b.x)} ${n(b.y)}l5 -3.5v7z` : `M${n(b.x)} ${n(b.y)}l-5 -3.5v7z`;
const n = (v: number) => Math.round(v * 2) / 2;

/** Which days people work, from a list of weekdays and holidays. */
/** As many working days as between these two, both included, from another day on. */
export function sameLength(
  from: string,
  was: { start_on: string; due_on: string },
  works: (day: number) => boolean,
): string {
  let left = 0;
  for (let day = dayOf(was.start_on); day <= dayOf(was.due_on); day++) if (works(day)) left++;
  let day = dayOf(from);
  // A calendar always has a working day, and holidays come to an end
  for (left = Math.max(1, left); ; day++) if (works(day) && --left === 0) return dateOf(day);
}

export function worksOn(working: { weekdays: number[]; holidays: { day: string }[] }) {
  const [days, off] = [
    new Set(working.weekdays),
    new Set(working.holidays.map((h) => dayOf(h.day))),
  ];
  return (n: Day) => days.has(weekday(n)) && !off.has(n);
}

/** In words, from the first day to the last. */
export function saySpan(d: Dates): string {
  const say = (v: string) => day.format(new Date(v));
  if (!d.start_on && !d.due_on) return "no dates";
  if (!d.start_on || !d.due_on || d.start_on === d.due_on)
    return say((d.due_on ?? d.start_on) as string);
  return `${say(d.start_on)} to ${say(d.due_on)}`;
}

/** "3 days later than planned", or nothing when it ends as planned. */
export function sayLate(planned: string | null | undefined, now: string | null): string | null {
  if (!planned || !now || planned === now) return null;
  const by = dayOf(now) - dayOf(planned);
  return `${Math.abs(by)} ${Math.abs(by) === 1 ? "day" : "days"} ${by > 0 ? "later" : "earlier"} than planned`;
}

export const lastDay = (dates: Dates[]): string | null =>
  dates.reduce<string | null>((last, d) => {
    const end = d.due_on ?? d.start_on;
    return end && (!last || end > last) ? end : last;
  }, null);

/** The first day of the month that is `by` months from the one this day is in. */
export function monthFrom(n: Day, by: number): Day {
  const d = new Date(n * DAY_MS);
  return Math.round(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + by, 1) / DAY_MS);
}
/** Whole weeks that show all of a month. */
export function weeksOf(first: Day): Day[][] {
  const weeks: Day[][] = [];
  for (let n = monday(first); n < monthFrom(first, 1); n += 7)
    weeks.push([0, 1, 2, 3, 4, 5, 6].map((i) => n + i));
  return weeks;
}
