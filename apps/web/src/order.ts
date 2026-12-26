/** A loaded list of tasks: which are the same as before, and where each one stands. */
import type { Task, TaskChange } from "@stratum/api-client";

export const same = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b);

/** Put a task into the loaded list, unless the list already has it newer. The same version still
 * counts: a parent's progress changes without the parent itself changing. */
export function place(tasks: Task[] | undefined, task: Task): Task[] | undefined {
  if (!tasks) return tasks;
  const known = tasks.find((t) => t.id === task.id);
  if (known && (known.version > task.version || same(known, task))) return tasks;
  const byRank = (a: Task, b: Task) =>
    a.rank < b.rank ? -1 : a.rank > b.rank ? 1 : a.id < b.id ? -1 : 1;
  return [...tasks.filter((t) => t.id !== task.id), task].sort(byRank);
}

/** The same object for a task that did not change, wherever it stands now, so only the others are
 * drawn again. By default the cache compares place by place, and one move changes every place. */
export function keepSame(before: Task[] | undefined, now: Task[]): Task[] {
  if (!before || before === now) return now;
  const known = new Map(before.map((t) => [t.id, t]));
  const kept = now.map((t) => {
    const old = known.get(t.id);
    return old && same(old, t) ? old : t;
  });
  return kept.length === before.length && kept.every((t, i) => t === before[i]) ? before : kept;
}

/** A rank that sorts in the right place until the server gives the real one. No real rank ends in
 * 0, so nothing else can stand between a task and its own rank with a 0 after it. */
export function rankBeside(tasks: Task[], task: Task, beside: TaskChange["place"]): string {
  const others = tasks.filter((t) => t.id !== task.id);
  const at = others.findIndex((t) => t.id === beside?.task_id);
  if (!beside || at < 0) return task.rank;
  return `${others[beside.side === "after" ? at : at - 1]?.rank ?? ""}0`;
}
