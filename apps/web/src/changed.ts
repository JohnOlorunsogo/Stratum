/** A change field by field. Each of a project's own fields counts on its own, so two people who
 * fill in different ones do not get in each other's way. */
import { same } from "./order.ts";

const OWN = "custom.";

export const partsOf = (change: object): [name: string, value: unknown][] =>
  Object.entries(change).flatMap(([field, value]) =>
    field === "custom"
      ? Object.entries(value as object).map(([id, v]): [string, unknown] => [OWN + id, v])
      : [[field, value] as [string, unknown]],
  );

/** The id of the project's own field, when it is one. */
export const ownField = (name: string): string | null =>
  name.startsWith(OWN) ? name.slice(OWN.length) : null;

export function partOf(record: object, name: string): unknown {
  const all = record as Record<string, unknown>;
  const id = ownField(name);
  return id ? ((all.custom as Record<string, unknown> | undefined)?.[id] ?? null) : all[name];
}

/** What two people changed at once, to different values. */
export const clashes = (base: object, theirs: object, change: object) =>
  partsOf(change).filter(([name, mine]) => {
    const now = partOf(theirs, name);
    return !same(now, partOf(base, name)) && !same(now, mine);
  });
