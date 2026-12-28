/** What the dashboards say about the figures they get. */
import type { BudgetUse, ProjectLine } from "@stratum/api-client";

export type Stand = "off_track" | "at_risk" | "no_news" | "on_track" | "resting";

/** The most urgent first. That is also their order on the page. */
export const STANDS = ["off_track", "at_risk", "no_news", "on_track", "resting"] as const;
export const STAND_NAMES: Record<Stand, string> = {
  off_track: "Off track",
  at_risk: "At risk",
  no_news: "No news",
  on_track: "On track",
  resting: "Planned or on hold",
};

/** A project that is under way and that nobody says anything about is worth a question. One that
 * has not begun, or rests, is not. */
export const standOf = (p: Pick<ProjectLine, "health" | "status">): Stand =>
  p.health ?? (p.status === "active" ? "no_news" : "resting");
export const needsLook = (p: ProjectLine) => STANDS.indexOf(standOf(p)) < 3;

/** In whole percent, and never 100 before all of it is there. */
export const share = (n: number, of: number) => (of > 0 ? Math.floor((100 * n) / of) : 0);
export const doneOf = (p: ProjectLine) => (p.tasks ? share(p.tasks_done, p.tasks) : null);

/** How far the tasks are behind the time that is gone. */
const behind = (p: ProjectLine) => (p.gone === null ? 0 : p.gone - (doneOf(p) ?? p.gone));

export function inOrder(projects: ProjectLine[]): ProjectLine[] {
  const rank = (p: ProjectLine) => STANDS.indexOf(standOf(p));
  return projects.toSorted((a, b) => rank(a) - rank(b) || behind(b) - behind(a) || b.late - a.late);
}

export const countOf = (n: number, one: string, many = `${one}s`) =>
  `${n.toLocaleString()} ${n === 1 ? one : many}`;

/** One sentence about the project to look at first. Null when none needs it. */
export function whyLook(first: ProjectLine | undefined, budget?: BudgetUse): string | null {
  if (!first || !needsLook(first)) return null;
  const stand = standOf(first);
  const start = stand === "no_news" ? "Nobody has said how" : first.name;
  const done = doneOf(first);
  const facts = [
    ...(budget && budget.percent >= 50 ? [`${budget.percent}% of its budget is used`] : []),
    ...(first.gone !== null && first.gone >= 50 ? [`${first.gone}% of its time is gone`] : []),
  ].slice(0, 1);
  if (done !== null) facts.push(`${done}% of its tasks are done`);
  const says =
    stand === "no_news" ? `${start} ${first.name} is doing` : `${start} is ${words(stand)}`;
  return `${says}${facts.length ? `: ${facts.join(" and ")}` : ""}.`;
}
const words = (stand: Stand) => STAND_NAMES[stand].toLowerCase();

/** Whole days since then. */
export const daysSince = (at: string, now = Date.now()) =>
  Math.max(0, Math.floor((now - Date.parse(at)) / 86_400_000));
export const sayAge = (days: number) => (days === 0 ? "today" : countOf(days, "day"));
export const ago = (days: number) => (days === 0 ? "today" : `${countOf(days, "day")} ago`);

/** Round numbers from 0 to at least `most`, few enough to read. */
export function scaleTo(most: number): number[] {
  const rough = Math.max(most / 4, 1);
  const ten = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((n) => n * ten).find((n) => n >= rough) as number;
  return Array.from({ length: Math.max(1, Math.ceil(most / step)) + 1 }, (_, n) => n * step);
}

export interface Sum {
  currency: string;
  amount: number;
  of: number;
}

/** Amounts of one currency are never added to those of another. The largest number of budgets
 * decides which one comes first. */
export function sums(budgets: BudgetUse[]): Sum[] {
  const by = new Map<string, Sum & { n: number }>();
  for (const b of budgets) {
    if (b.currency === null || b.used_minor === null || b.amount_minor === null) continue;
    const s = by.get(b.currency) ?? { currency: b.currency, amount: 0, of: 0, n: 0 };
    s.amount += b.used_minor;
    s.of += b.amount_minor;
    s.n += 1;
    by.set(b.currency, s);
  }
  return [...by.values()]
    .toSorted((a, b) => b.n - a.n || a.currency.localeCompare(b.currency))
    .map(({ n: _, ...s }) => s);
}

/** Groups a list by currency, the one with most lines first. */
export function byCurrency<T extends { currency: string }>(lines: T[]): [string, T[]][] {
  const by = Map.groupBy(lines, (l) => l.currency);
  return [...by].toSorted((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
}

export const sayHours = (secs: number) => Math.round(secs / 3600).toLocaleString();
