/** How someone looks at a project's tasks: a filter, an order, groups and columns. It lives in the
 * page's address, so it survives a reload and can be sent to a colleague. */
import type { ProjectView, Settings, Task } from "@stratum/api-client";
import { same } from "@stratum/shared/order";

/** Other ways to show tasks than as a list. */
export type Show = "board" | "gantt" | "calendar";
export const isShow = (v: unknown): v is Show => v === "board" || v === "gantt" || v === "calendar";

export type Look = Omit<Settings, "show">;

const LISTS = ["status", "owner", "label", "field"] as const;
const FILTERS = ["q", ...LISTS, "priority", "due"] as const;
const DUE = ["overdue", "today", "week", "none"] as const;

export const USUAL = ["number", "status", "owner", "due_on"];

/** Leaves out whatever is empty or makes no sense: an address can hold anything. */
export function readLook(raw: unknown): Look {
  const s = (typeof raw === "object" && raw !== null ? raw : {}) as Record<string, unknown>;
  const look: Look = {};
  const text = (v: unknown): v is string => typeof v === "string" && v !== "";
  const texts = (v: unknown) => (Array.isArray(v) ? v.filter(text) : []);
  if (text(s.q)) look.q = s.q;
  for (const f of LISTS) {
    const list = texts(s[f]);
    if (list.length > 0) look[f] = list;
  }
  const priority = Array.isArray(s.priority)
    ? s.priority.filter((p) => Number.isInteger(p) && p >= 0 && p <= 3)
    : [];
  if (priority.length > 0) look.priority = priority as number[];
  const due = DUE.find((d) => d === s.due);
  if (due) look.due = due;
  if (text(s.sort)) look.sort = s.sort;
  if (text(s.group)) look.group = s.group;
  if (Array.isArray(s.columns) && !same(s.columns, USUAL)) look.columns = texts(s.columns);
  return look;
}

/** The same look, however its parts were put together. */
export const sameLook = (a: Look, b: Look): boolean => {
  const ordered = (l: Look) => Object.entries(readLook(l)).sort(([x], [y]) => (x < y ? -1 : 1));
  return same(ordered(a), ordered(b));
};

export const narrows = (look: Look): boolean => FILTERS.some((f) => look[f] !== undefined);

export function withoutFilter(look: Look): Look {
  return Object.fromEntries(
    Object.entries(look).filter(([f]) => !(FILTERS as readonly string[]).includes(f)),
  );
}

export interface Group {
  id: string;
  text: string;
  tasks: Task[];
}

const PRIORITIES = ["Critical", "High", "Normal", "Low"];

/** Splits tasks into the groups of a look, in their usual order. None is left empty. */
export function groupsOf(
  tasks: Task[],
  by: string,
  view: ProjectView,
  nameOf: (id: string) => string,
): Group[] {
  const NONE = "";
  const field = view.fields.find((f) => f.id === by);
  const valueIn = (t: Task): string => {
    if (by === "status") return t.status_id;
    if (by === "priority") return String(t.priority);
    if (by === "owner") return t.owner_id ?? NONE;
    return String(t.custom[by] ?? NONE);
  };
  const parts = Map.groupBy(tasks, valueIn);
  let order: [id: string, text: string][];
  if (by === "status") order = view.statuses.map((s) => [s.id, s.name]);
  else if (by === "priority") order = PRIORITIES.map((p, i) => [String(i), p]);
  else if (field?.kind === "choice") order = field.choices.map((c) => [c.id, c.name]);
  else {
    order = [...parts.keys()]
      .filter((id) => id !== NONE)
      .map((id): [string, string] => [id, nameOf(id)])
      .sort(([, a], [, b]) => a.localeCompare(b));
  }
  order.push([NONE, by === "owner" ? "No owner" : `No ${field?.name.toLowerCase() ?? "value"}`]);
  return order.flatMap(([id, text]) => {
    const found = parts.get(id);
    return found ? [{ id: id || "none", text, tasks: found }] : [];
  });
}
