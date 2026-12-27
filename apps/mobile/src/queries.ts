/** What the screens ask the server for. */
import {
  data,
  ifMatch,
  type Organization,
  type SheetView,
  type Task,
  type TaskChange,
  type TaskDetail,
  type WorkItem,
} from "@stratum/api-client";
import { merge } from "@stratum/shared/merge";
import type { Named } from "@stratum/shared/rich";
import { infiniteQueryOptions, queryOptions, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef } from "react";
import { api, queries } from "./api.ts";

type Cursor = string | null;
interface Page<T> {
  items: T[];
  next_cursor: Cursor;
}
const next = {
  initialPageParam: null as Cursor,
  getNextPageParam: (last: Page<unknown>) => last.next_cursor,
};
const after = (cursor: Cursor) => (cursor ? { cursor } : {});

async function everything<T>(page: (cursor: Cursor) => Promise<Page<T>>): Promise<T[]> {
  const all: T[] = [];
  let cursor: Cursor = null;
  do {
    const found: Page<T> = await page(cursor);
    all.push(...found.items);
    cursor = found.next_cursor;
  } while (cursor);
  return all;
}

// --- who, and where ---------------------------------------------------------------

export const meQuery = queryOptions({
  queryKey: ["me"],
  queryFn: () => data(api.GET("/v1/me")),
});

export function useOrg(id: string): Organization | undefined {
  const { data: me } = useQuery(meQuery);
  return me?.organizations.find((o) => o.id === id);
}

export const projectQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

/** For choosing one to log time on. */
export const myProjectsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["projects", org_id, "mine"],
    queryFn: () =>
      everything((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/projects", {
            params: { path: { org_id }, query: { mine: true, limit: 200, ...after(cursor) } },
          }),
        ),
      ),
    refetchInterval: false,
  });

const projectPeopleQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id, "people"],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/members", {
          params: { path: { org_id, project_id } },
        }),
      ),
    refetchInterval: false,
  });

/** The people on a project, to name them and to say whose something is. */
export function usePeople(org: string, project: string | undefined) {
  const { data: on } = useQuery({
    ...projectPeopleQuery(org, project ?? ""),
    enabled: project !== undefined,
  });
  return useMemo(() => {
    const byId = new Map((on?.people ?? []).map((p) => [p.user_id, p.name]));
    const named: Named[] = [...byId].map(([id, name]) => ({ kind: "user", id, name }));
    return {
      named: named.sort((a, b) => a.name.localeCompare(b.name)),
      nameOf: (id: string | null) => (id ? (byId.get(id) ?? "Someone who left") : "Nobody"),
    };
  }, [on]);
}

// --- tasks ----------------------------------------------------------------------------

export const workQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["work", org_id],
    queryFn: () =>
      everything<WorkItem>((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/my-work", {
            params: { path: { org_id }, query: { limit: 200, ...after(cursor) } },
          }),
        ),
      ),
  });

export const taskQuery = (org_id: string, task_id: string) =>
  queryOptions({
    queryKey: ["task", org_id, task_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/tasks/{task_id}", { params: { path: { org_id, task_id } } })),
  });

export async function changeTask(org_id: string, base: Task, body: TaskChange): Promise<void> {
  const { queryKey } = taskQuery(org_id, base.id);
  const keep = (task: Task) =>
    queries.setQueryData(queryKey, (now) => (now ? { ...now, ...task } : (task as TaskDetail)));
  const send = (version: number) =>
    data(
      api.PATCH("/v1/orgs/{org_id}/tasks/{task_id}", {
        params: { path: { org_id, task_id: base.id }, header: { "if-match": ifMatch(version) } },
        body,
      }),
    );
  keep(await merge<Task, TaskChange>(base, body, send, keep));
  await queries.invalidateQueries({ queryKey: ["work", org_id] });
}

export const commentsQuery = (org_id: string, task_id: string) =>
  infiniteQueryOptions({
    queryKey: ["comments", org_id, task_id],
    queryFn: ({ pageParam }) =>
      data(
        api.GET("/v1/orgs/{org_id}/comments", {
          params: { path: { org_id }, query: { task_id, limit: 30, ...after(pageParam) } },
        }),
      ),
    ...next,
  });

// --- time -----------------------------------------------------------------------------

export const reloadTime = (org: string) => queries.invalidateQueries({ queryKey: ["time", org] });

/** One per person, over all organizations. */
export const timerQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "timer"],
    queryFn: async () =>
      (await data(api.GET("/v1/orgs/{org_id}/timer", { params: { path: { org_id } } }))).timer,
  });

export const weekQuery = (org_id: string, week_on: string) =>
  queryOptions({
    queryKey: ["time", org_id, "week", week_on],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/weeks/{week_on}", { params: { path: { org_id, week_on } } })),
  });

export const sheetsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "waiting"],
    queryFn: () =>
      everything<SheetView>((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/timesheets", {
            params: { path: { org_id }, query: { limit: 200, ...after(cursor) } },
          }),
        ),
      ),
  });

export const sheetQuery = (org_id: string, sheet_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "sheet", sheet_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/timesheets/{sheet_id}", {
          params: { path: { org_id, sheet_id } },
        }),
      ),
    // What is approved is what is on the screen, so it does not change under a thumb
    refetchInterval: false,
  });

// --- notices ----------------------------------------------------------------------------

export const noticesQuery = (org_id: string) =>
  infiniteQueryOptions({
    queryKey: ["notices", org_id, "list"],
    queryFn: ({ pageParam }) =>
      data(
        api.GET("/v1/orgs/{org_id}/notifications", {
          params: { path: { org_id }, query: { limit: 30, ...after(pageParam) } },
        }),
      ),
    ...next,
  });

export const unreadQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["notices", org_id, "unread"],
    queryFn: async () =>
      (
        await data(
          api.GET("/v1/orgs/{org_id}/notifications/unread-count", { params: { path: { org_id } } }),
        )
      ).count,
  });

type Read = { ids: string[] } | { about_id: string } | { until: string };
export async function readNotices(org_id: string, body: Read): Promise<void> {
  await data(
    api.POST("/v1/orgs/{org_id}/notifications/read", { params: { path: { org_id } }, body }),
  );
  await queries.invalidateQueries({ queryKey: ["notices", org_id] });
}

/** Whoever opens the thing itself does not need to be told of it any more. */
export function useSeen(org: string, about_id: string): void {
  const { data: unread } = useQuery(unreadQuery(org));
  const seen = useRef("");
  useEffect(() => {
    if (unread === undefined || seen.current === about_id) return;
    seen.current = about_id;
    if (unread > 0) void readNotices(org, { about_id }).catch(() => undefined);
  }, [org, about_id, unread]);
}

export const preferencesQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["notice-preferences", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/notification-preferences", { params: { path: { org_id } } })),
    refetchInterval: false,
  });

// --- for clients ----------------------------------------------------------------------------

export const portalsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["portal", org_id, "list"],
    queryFn: async () =>
      (await data(api.GET("/v1/orgs/{org_id}/portal/projects", { params: { path: { org_id } } })))
        .items,
  });

export const portalQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["portal", org_id, project_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/portal/projects/{project_id}", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

export const portalTalkQuery = (
  org_id: string,
  project_id: string,
  about: { task_id?: string; file_id?: string },
) =>
  infiniteQueryOptions({
    queryKey: ["comments", org_id, project_id, about],
    queryFn: ({ pageParam }) =>
      data(
        api.GET("/v1/orgs/{org_id}/portal/projects/{project_id}/comments", {
          params: {
            path: { org_id, project_id },
            query: { ...about, limit: 30, ...after(pageParam) },
          },
        }),
      ),
    ...next,
  });
