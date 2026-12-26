import type { ProjectView, Task } from "@stratum/api-client";

/** The server decides. This only keeps the screen from offering what it would refuse. */
export const mayChange = (view: ProjectView, task: Task, me: string): boolean =>
  view.actions.includes("can_edit_any_task") ||
  (view.actions.includes("can_edit_own_task") &&
    (task.owner_id === me || task.contributor_ids.includes(me)));
