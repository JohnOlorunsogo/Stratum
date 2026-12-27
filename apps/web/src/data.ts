import {
  ApiError,
  type Client,
  createApi,
  data,
  ifMatch,
  newKey,
  type Project,
  type SavedView,
  type Task,
  type TaskChange,
  type TaskDetail,
  type WorkItem,
} from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import {
  infiniteQueryOptions,
  keepPreviousData,
  QueryCache,
  QueryClient,
  queryOptions,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useState, useSyncExternalStore } from "react";
import { clashes } from "./changed.ts";
import { tokenUsed } from "./emailed.ts";
import { type Change, live, MINE } from "./live.ts";
import type { Look } from "./look.ts";
import { keepSame, place, rankBeside, same } from "./order.ts";
import { refresh } from "./session.ts";

export type ProjectStatus = Project["status"];

/** What an organization may still ask for before it opens. */
export const NEEDS = new Set(["held", "locked", "second_factor", "sign_in_again"]);

export const api = createApi(refresh);
export const queries = new QueryClient({
  queryCache: new QueryCache({
    onError: (e) => {
      // The organization's rules changed under us: load again what it asks for
      if (e instanceof ApiError && NEEDS.has(e.code)) {
        void queries.invalidateQueries({ queryKey: ["me"] });
      }
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // Trying again helps when the server is struggling, not when it has said no
      retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status < 500),
    },
  },
});

/** What else must go when someone signs in or out. */
export const alsoForget = new Set<() => void>();

/** Someone signed in or out: nothing loaded for the last person may stay. The emailed links keep
 * theirs, because each can be read only until it is used. */
export function forget(): void {
  tokenUsed();
  for (const also of alsoForget) also();
  queries.removeQueries({
    predicate: (q) => !["enrol", "invitation"].includes(String(q.queryKey[0])),
  });
}

/** Every page of a list, one after the other. */
export async function everything<T>(
  page: (cursor: string | null) => Promise<{ items: T[]; next_cursor: string | null }>,
): Promise<T[]> {
  const all: T[] = [];
  let cursor: string | null = null;
  do {
    const next = await page(cursor);
    all.push(...next.items);
    cursor = next.next_cursor;
  } while (cursor);
  return all;
}

export const meQuery = queryOptions({
  queryKey: ["me"],
  queryFn: () => data(api.GET("/v1/me")),
  staleTime: 5 * 60_000,
});

/** Lists that change slowly and are not followed live. */
const SLOW = { refetchInterval: 30_000 };

/** The projects someone is on, for the rail. The projects page finds all the others. */
export const RAIL = 8;
export const projectsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["projects", org_id, "mine"],
    queryFn: async () =>
      (
        await data(
          api.GET("/v1/orgs/{org_id}/projects", {
            params: { path: { org_id }, query: { limit: RAIL, mine: true } },
          }),
        )
      ).items,
    ...SLOW,
  });

/** Open tasks they own or help with, the most urgent first. */
export const myWorkQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["my-work", org_id, "mine"],
    queryFn: () =>
      everything<WorkItem>((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/my-work", {
            params: { path: { org_id }, query: { limit: 200, ...(cursor ? { cursor } : {}) } },
          }),
        ),
      ),
    ...SLOW,
  });

/** Open tasks without an owner, in projects they lead or manage. Only a first few: a plan that is
 * still being filled in can have hundreds. */
export const needsOwnerQuery = (org_id: string) =>
  infiniteQueryOptions({
    queryKey: ["my-work", org_id, "needs-owner"],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/my-work", {
          params: {
            path: { org_id },
            query: { limit: 10, needs_owner: true, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    ...SLOW,
  });

export type ProjectFilter = { q?: string; status?: ProjectStatus; archived?: boolean };
export const projectListQuery = (org_id: string, filter: ProjectFilter) =>
  infiniteQueryOptions({
    queryKey: ["projects", org_id, "list", filter],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/projects", {
          params: {
            path: { org_id },
            query: { limit: 50, ...filter, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    placeholderData: keepPreviousData,
    ...SLOW,
  });

/** Everyone they may open, to choose from. */
export const everyProjectQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["projects", org_id, "every"],
    queryFn: () =>
      everything<Project>((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/projects", {
            params: { path: { org_id }, query: { limit: 200, ...(cursor ? { cursor } : {}) } },
          }),
        ),
      ),
  });

export const clientsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["clients", org_id],
    queryFn: () =>
      everything<Client>((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/clients", {
            params: { path: { org_id }, query: { limit: 200, ...(cursor ? { cursor } : {}) } },
          }),
        ),
      ),
    ...SLOW,
  });

export const clientQuery = (org_id: string, client_id: string) =>
  queryOptions({
    queryKey: ["clients", org_id, client_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/clients/{client_id}", {
          params: { path: { org_id, client_id } },
        }),
      ),
    ...SLOW,
  });

export const organizationQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["organization", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}", { params: { path: { org_id } } })),
  });

export const membersQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["members", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/members", { params: { path: { org_id } } })),
  });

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

/** Who is on a project, and everyone who can be given a task there. Starts with the project's own
 * key, so whatever reloads the project reloads this too. */
export const projectPeopleQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id, "people"],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/members", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

export const teamsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["teams", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/teams", { params: { path: { org_id } } })),
    ...SLOW,
  });

export const closedProjectsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["closed-projects", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/closed-projects", { params: { path: { org_id } } })),
    ...SLOW,
  });

/** Projects this person may restore. */
export const deletedProjectsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["deleted-projects", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/deleted-projects", { params: { path: { org_id } } })),
    ...SLOW,
  });

/** The last change that is certainly in the tasks loaded for each project. */
const taskSeq = new Map<string, number>();

export const tasksQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["tasks", org_id, project_id],
    queryFn: async () => {
      let seq: number | null = null;
      const tasks = await everything<Task>(async (cursor) => {
        const page = await data(
          api.GET("/v1/orgs/{org_id}/tasks", {
            params: {
              path: { org_id },
              query: { project_id, limit: 1000, ...(cursor ? { cursor } : {}) },
            },
          }),
        );
        // Changes after the first page can be missing from it
        seq ??= page.seq;
        return page;
      });
      taskSeq.set(project_id, seq ?? 0);
      return tasks;
    },
    structuralSharing: (before, now) => keepSame(before as Task[] | undefined, now as Task[]),
  });

/** Which tasks a look shows, and in what order. Only the server decides that. */
export const matchingQuery = (org_id: string, project_id: string, look: Look) => {
  const { group: _, columns: __, ...filter } = look;
  return queryOptions({
    queryKey: ["matching", org_id, project_id, filter],
    queryFn: async () =>
      (
        await data(
          api.GET("/v1/orgs/{org_id}/matching-tasks", {
            params: { path: { org_id }, query: { ...filter, project_id, today: today() } },
          }),
        )
      ).ids,
    placeholderData: keepPreviousData,
  });
};

/** What waits for what, and how much each task can slip. See plan.ts */
const replan = (org: string, project: string) =>
  queries.invalidateQueries({ queryKey: ["project", org, project, "plan"] });

/** Something changed, so other tasks may match now, and the plan can be another. Changes that come
 * together ask once. */
const rematching = new Map<string, ReturnType<typeof setTimeout>>();
function rematch(org: string, project: string): void {
  clearTimeout(rematching.get(project));
  rematching.set(
    project,
    setTimeout(() => {
      void queries.invalidateQueries({ queryKey: ["matching", org, project] });
      void replan(org, project);
    }, 100),
  );
}

/** Under the project's own key, so a change to a shared view reloads them too. */
export const viewsQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id, "views"],
    queryFn: (): Promise<SavedView[]> =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/views", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

export const taskQuery = (org_id: string, task_id: string) =>
  queryOptions({
    queryKey: ["task", org_id, task_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/tasks/{task_id}", { params: { path: { org_id, task_id } } })),
  });

export function saveTask(org: string, task: TaskDetail): void {
  const { description: _, ...row } = task;
  const list = tasksQuery(org, task.project_id).queryKey;
  const before = queries.getQueryData(list)?.find((t) => t.id === task.id);
  queries.setQueryData(list, (tasks) => place(tasks, row));
  rematch(org, task.project_id);
  queries.setQueryData(taskQuery(org, task.id).queryKey, (known) =>
    known && known.version <= task.version ? task : known,
  );
  if (before?.status_id === task.status_id && before.parent_id === task.parent_id) return;
  recount(org, task.project_id, [before?.parent_id, task.parent_id]);
}

/** Load tasks again whose subtasks changed: they show how many of them are done. */
function recount(org: string, project: string, parents: (string | null | undefined)[]): void {
  const list = tasksQuery(org, project).queryKey;
  for (const id of new Set(parents)) {
    if (id && queries.getQueryData(list)?.some((t) => t.id === id)) {
      void queries.fetchQuery({ ...taskQuery(org, id), staleTime: 0 }).then(
        (parent) => saveTask(org, parent),
        () => queries.invalidateQueries({ queryKey: list }),
      );
    }
  }
}

/** Take a deleted task off the screen, with everything under it. */
export function dropTask(org: string, project: string, id: string): void {
  const list = tasksQuery(org, project).queryKey;
  const tasks = queries.getQueryData(list) ?? [];
  const gone = new Set([id]);
  // Parents can come after their subtasks in the list, so look until nothing more turns up
  for (let before = 0; before !== gone.size; ) {
    before = gone.size;
    for (const t of tasks) if (t.parent_id && gone.has(t.parent_id)) gone.add(t.id);
  }
  queries.setQueryData(list, (now) => now?.filter((t) => !gone.has(t.id)));
  rematch(org, project);
  recount(org, project, [tasks.find((t) => t.id === id)?.parent_id]);
}

export async function createTask(
  org_id: string,
  project_id: string,
  title: string,
  key = newKey(),
  parent_id: string | null = null,
) {
  const task = await data(
    api.POST("/v1/orgs/{org_id}/tasks", {
      params: { path: { org_id }, header: { "idempotency-key": key } },
      body: { project_id, title, priority: 2, parent_id },
    }),
  );
  saveTask(org_id, task);
  return task;
}

/** Someone else changed the same field while it was being edited here. */
export class Clash<T> extends Error {
  readonly current: T;
  constructor(current: T) {
    super("Someone else changed this first");
    this.current = current;
  }
}

/** Save one change. `base` is the record as it was when the person began editing.
 * If someone else changed a different field meanwhile, both changes stand. If they changed the
 * same one, the person decides. */
export async function merge<T extends { version: number }, C extends object>(
  base: T,
  change: C,
  send: (version: number) => Promise<T>,
  onNewer: (current: T) => void = () => {},
): Promise<T> {
  let version = base.version;
  for (let tries = 0; ; tries++) {
    try {
      return await send(version);
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 412 || !e.current) throw e;
      const current = e.current as T;
      onNewer(current);
      if (clashes(base, current, change).length > 0 || tries >= 3) throw new Clash(current);
      version = current.version;
    }
  }
}

export async function changeTask(org_id: string, base: Task, body: TaskChange): Promise<Task> {
  const newer = (task: Task) => saveTask(org_id, task as TaskDetail);
  const send = (version: number) =>
    data(
      api.PATCH("/v1/orgs/{org_id}/tasks/{task_id}", {
        params: { path: { org_id, task_id: base.id }, header: { "if-match": ifMatch(version) } },
        body,
      }),
    );
  const task = await merge(base, body, send, newer);
  newer(task);
  return task;
}

/** Put a task in a status, next to another task, or both. The screen shows it there at once and
 * takes it back if the server says no. */
export async function moveTask(
  org: string,
  task: Task,
  status_id: string,
  beside: TaskChange["place"],
): Promise<void> {
  const change = {
    ...(status_id === task.status_id ? {} : { status_id }),
    ...(beside ? { place: beside } : {}),
  };
  if (Object.keys(change).length === 0) return;
  const { queryKey } = tasksQuery(org, task.project_id);
  const rank = rankBeside(queries.getQueryData(queryKey) ?? [], task, beside);
  const shown = { ...task, status_id, rank };
  queries.setQueryData(queryKey, (tasks) => place(tasks, shown));
  try {
    await changeTask(org, task, change);
  } catch (e) {
    queries.setQueryData(queryKey, (tasks) =>
      tasks?.some((t) => same(t, shown)) ? place(tasks, task) : tasks,
    );
    throw e;
  }
  if (status_id !== task.status_id) recount(org, task.project_id, [task.parent_id]);
}

export const reloadProject = (org: string, project: string) =>
  queries.invalidateQueries({ queryKey: ["project", org, project] });
export const reloadTasks = (org: string, project: string) =>
  Promise.all([
    reloadProject(org, project),
    queries.invalidateQueries({ queryKey: ["tasks", org, project] }),
    queries.invalidateQueries({ queryKey: ["matching", org, project] }),
    queries.invalidateQueries({ queryKey: ["task", org] }),
  ]);

/** Everything a project's screen needs, asked for at once. */
export function loadProject(org: string, project: string): void {
  void queries.prefetchQuery(tasksQuery(org, project));
  void queries.prefetchQuery(projectQuery(org, project));
  void queries.prefetchQuery(projectPeopleQuery(org, project));
  void queries.prefetchQuery(membersQuery(org));
  void queries.prefetchQuery(viewsQuery(org, project));
}

export interface Revised {
  by: string | null;
  at: number;
}

/** Follow a project while it is on screen. Returns who changed which tasks a moment ago. */
export function useLiveProject(org: string, project: string, me: string): Map<string, Revised> {
  const client = useQueryClient();
  const [revised, setRevised] = useState(new Map<string, Revised>());
  useEffect(() => {
    setRevised(new Map());
    const timers = new Set<ReturnType<typeof setTimeout>>();
    const list = tasksQuery(org, project);
    /** Load the tasks again, unless they have this change already. */
    const catchUp = async (upTo?: number) => {
      if (upTo !== undefined) {
        // What is on its way may well have it
        if (client.getQueryState(list.queryKey)?.fetchStatus === "fetching")
          await client.fetchQuery(list).catch(() => {});
        if ((taskSeq.get(project) ?? -1) >= upTo) return;
      }
      await client.invalidateQueries({ queryKey: list.queryKey });
    };
    let news: ReturnType<typeof setTimeout> | undefined;
    /** The list of what happened is written a moment after the change itself. */
    const happened = () => {
      clearTimeout(news);
      news = setTimeout(() => {
        void client.invalidateQueries({ queryKey: ["activity", org, project] });
        void client.invalidateQueries({ queryKey: ["portal", org, project] });
        void client.invalidateQueries({ queryKey: ["project", org, project, "summary"] });
      }, 1_000);
    };
    // For a change made just before this page opened
    happened();
    const reload = (upTo?: number) => {
      void catchUp(upTo);
      happened();
      rematch(org, project);
      void client.invalidateQueries({ queryKey: ["project", org, project] });
      void client.invalidateQueries({ queryKey: ["task", org] });
      void client.invalidateQueries({ queryKey: ["comments", org] });
      void client.invalidateQueries({ queryKey: ["files", org] });
      // Of the money, only what is about a project. The timer and approvals look for themselves
      void client.invalidateQueries({
        predicate: ({ queryKey: [what, where, , about] }) =>
          what === "time" && where === org && about === project,
      });
    };
    const mark = (change: Change) => {
      const at = Date.now();
      setRevised((m) => new Map(m).set(change.subject, { by: change.actor, at }));
      const timer = setTimeout(() => {
        timers.delete(timer);
        setRevised((m) => {
          if (m.get(change.subject)?.at !== at) return m;
          const next = new Map(m);
          next.delete(change.subject);
          return next;
        });
      }, 20_000);
      timers.add(timer);
    };
    let asking = 0;
    let crowd: ReturnType<typeof setTimeout> | undefined;
    const onChange = async (change: Change) => {
      happened();
      if (change.type.startsWith("file."))
        return void client.invalidateQueries({ queryKey: ["files", org] });
      if (change.type.startsWith("collab.approval."))
        return void client.invalidateQueries({ queryKey: ["project", org, project, "approvals"] });
      if (change.type.startsWith("collab."))
        return void client.invalidateQueries({ queryKey: ["comments", org] });
      if (change.type === "work.plan.changed") return void replan(org, project);
      if (change.type.startsWith("time."))
        return void client.invalidateQueries({ queryKey: ["time", org] });
      if (!change.type.startsWith("work.task.")) return reload();
      // Still loading, so there is no list yet to put the task in
      if (!client.getQueryData(list.queryKey)) return catchUp(change.seq);
      // The project it went to hears of a changed task
      if (change.type === "work.task.moved") return dropTask(org, project, change.subject);
      if (change.type === "work.task.trashed") {
        void client.invalidateQueries({ queryKey: ["project", org, project, "trash"] });
        return dropTask(org, project, change.subject);
      }
      // Together with the new values, so the screen is drawn once
      const show = () => change.actor !== me && mark(change);
      const known = client.getQueryData(list.queryKey)?.find((t) => t.id === change.subject);
      if (known && known.version >= change.version) return show();
      // Many at once, such as an import: the whole list in one go
      if (asking >= 10) {
        show();
        clearTimeout(crowd);
        crowd = setTimeout(() => void catchUp(change.seq), 100);
        return;
      }
      asking++;
      try {
        const task = await data(
          api.GET("/v1/orgs/{org_id}/tasks/{task_id}", {
            params: { path: { org_id: org, task_id: change.subject } },
          }),
        );
        saveTask(org, task);
        show();
      } catch {
        reload();
      } finally {
        asking--;
      }
    };
    const stop = live.listen(org, project, { onChange: (c) => void onChange(c), onReload: reload });
    return () => {
      stop();
      clearTimeout(crowd);
      clearTimeout(news);
      for (const t of timers) clearTimeout(t);
    };
  }, [client, org, project, me]);
  return revised;
}

/** Follow someone's own work while it is on screen. Changes that come together load it once. */
export function useLiveWork(org: string): void {
  const client = useQueryClient();
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const reload = () => void client.invalidateQueries({ queryKey: ["my-work", org] });
    const soon = () => {
      clearTimeout(timer);
      timer = setTimeout(reload, 100);
    };
    const stop = live.listen(org, MINE, {
      onChange: (c) => c.type !== "notices.changed" && soon(),
      onReload: reload,
    });
    return () => {
      stop();
      clearTimeout(timer);
    };
  }, [client, org]);
}

export const useLiveState = () => useSyncExternalStore(live.watch, () => live.state);
