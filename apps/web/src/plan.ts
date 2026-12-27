/** The plan of a project: what waits for what, how it compares with the baseline, and what a move
 * would do to the rest. The server works all of it out. */
import { data, ifMatch, type ProjectView, type Shift } from "@stratum/api-client";
import { queryOptions } from "@tanstack/react-query";
import { api, queries, reloadProject } from "./data.ts";
import type { Dates } from "./timeline.ts";

export interface Move extends Dates {
  task_id: string;
  version: number;
  keep_days: boolean;
}

export const planQuery = (org_id: string, project_id: string) =>
  queryOptions({
    // Reloaded with the project, and after every change to a task: see data.ts
    queryKey: ["project", org_id, project_id, "plan"],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/plan", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

/** After what a task waits for changed, or how it repeats: neither is part of the task itself. */
export const reloadPlan = (org_id: string, project_id: string) =>
  Promise.all([
    queries.invalidateQueries({ queryKey: planQuery(org_id, project_id).queryKey }),
    queries.invalidateQueries({
      predicate: ({ queryKey: [what, org, , part] }) =>
        what === "task" && org === org_id && part === "history",
    }),
  ]);

export const previewQuery = (org_id: string, project_id: string, moves: Move[], since: number) =>
  queryOptions({
    queryKey: ["preview", org_id, project_id, moves, since],
    queryFn: () =>
      data(
        api.POST("/v1/orgs/{org_id}/projects/{project_id}/schedule:preview", {
          params: { path: { org_id, project_id } },
          body: { moves },
        }),
      ),
    // Each is for one state of the plan
    gcTime: 60_000,
    retry: false,
  });

export async function startProject(org_id: string, view: ProjectView): Promise<void> {
  await api.PATCH("/v1/orgs/{org_id}/projects/{project_id}", {
    params: {
      path: { org_id, project_id: view.id },
      header: { "if-match": ifMatch(view.version) },
    },
    body: { status: "active" },
  });
  await Promise.all([
    reloadProject(org_id, view.id),
    queries.invalidateQueries({ queryKey: ["projects", org_id] }),
  ]);
}

export const afterOf = (shifts: Shift[]): Map<string, Dates> =>
  new Map(shifts.map((s) => [s.task_id, s.after]));
