/** Templates that come with Stratum: what is said about them, and how one finds the right one. */
import type { Outline, Starter } from "@stratum/api-client";

export const count = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;

export function sayOutline(o: Outline): string {
  const days = o.days ? ` over ${count(o.days, "working day")}` : "";
  return `${count(o.tasks, "task")}${days}, ${count(o.roles.length, "role")}`;
}

/** Each field of work with its templates, in the order they came. */
export function byField(all: Starter[]): Map<string, Starter[]> {
  const found = new Map<string, Starter[]>();
  for (const s of all) found.set(s.category, [...(found.get(s.category) ?? []), s]);
  return found;
}

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();

/** Those that have every word somewhere. The ones named like it come first, then those also known
 *  by it, then those that only mention it. */
export function findStarters(all: Starter[], typed: string): Starter[] {
  const wanted = plain(typed).split(/\s+/).filter(Boolean);
  if (wanted.length === 0) return all;
  const has = (text: string) => wanted.every((w) => plain(text).includes(w));
  const rank = (s: Starter) => {
    const known = `${s.name} ${s.words.join(" ")}`;
    if (has(s.name)) return 0;
    if (has(known)) return 1;
    return has(`${known} ${s.category} ${s.description}`) ? 2 : 3;
  };
  return all
    .map((s) => ({ s, at: rank(s) }))
    .filter((f) => f.at < 3)
    .sort((a, b) => a.at - b.at)
    .map((f) => f.s);
}
