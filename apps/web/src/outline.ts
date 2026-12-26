import type { Task } from "@stratum/api-client";

/** Subtasks right after the task they belong to, and how deep each one is. A task whose parent is
 * not in the list stands on its own. */
export function outline(tasks: Task[]): { tasks: Task[]; levels: Map<string, number> } {
  const known = new Set(tasks.map((t) => t.id));
  const under = new Map<string | null, Task[]>();
  for (const t of tasks) {
    const parent = t.parent_id && known.has(t.parent_id) ? t.parent_id : null;
    under.set(parent, [...(under.get(parent) ?? []), t]);
  }
  const levels = new Map<string, number>();
  const out: Task[] = [];
  const walk = (parent: string | null, level: number) => {
    for (const t of under.get(parent) ?? []) {
      if (levels.has(t.id)) continue;
      levels.set(t.id, level);
      out.push(t);
      walk(t.id, level + 1);
    }
  };
  walk(null, 1);
  return { tasks: out, levels };
}
