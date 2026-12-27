/** Hours and money: what the screens ask for. Every key starts with "time" and the organization, so
 * one change to any of it can refresh all that is on screen. */
import { data, type SheetView } from "@stratum/api-client";
import { infiniteQueryOptions, queryOptions } from "@tanstack/react-query";
import { api, everything, queries } from "./data.ts";

export const reloadTime = (org: string) => queries.invalidateQueries({ queryKey: ["time", org] });

/** Not every change to these is announced to a screen, such as an approval in another project. */
const SLOW = { refetchInterval: 30_000 };

/** The timer is one per person over all organizations, so a stop elsewhere shows here too. */
export const timerQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "timer"],
    queryFn: async () =>
      (await data(api.GET("/v1/orgs/{org_id}/timer", { params: { path: { org_id } } }))).timer,
    ...SLOW,
  });

export const weekQuery = (org_id: string, week_on: string) =>
  queryOptions({
    queryKey: ["time", org_id, "week", week_on],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/weeks/{week_on}", { params: { path: { org_id, week_on } } })),
    ...SLOW,
  });

export const waitingSheetsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "waiting"],
    queryFn: () =>
      everything<SheetView>((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/timesheets", {
            params: { path: { org_id }, query: { limit: 200, ...(cursor ? { cursor } : {}) } },
          }),
        ),
      ),
    ...SLOW,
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
  });

/** Everyone's for leads and managers, and otherwise one's own. */
export const taskTimeQuery = (org_id: string, task_id: string) =>
  infiniteQueryOptions({
    queryKey: ["time", org_id, "task", task_id],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/time-entries", {
          params: {
            path: { org_id },
            query: { task_id, limit: 100, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });

export const budgetQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "budget", project_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/budget", {
          params: { path: { org_id, project_id } },
        }),
      ),
    ...SLOW,
  });

export const projectRatesQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "rates", project_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/rates", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

export const rateCardsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "cards"],
    queryFn: async () =>
      (await data(api.GET("/v1/orgs/{org_id}/rate-cards", { params: { path: { org_id } } }))).items,
  });

export const jobRolesQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["time", org_id, "job-roles"],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/job-roles", { params: { path: { org_id } } })),
  });

export const expensesQuery = (org_id: string, project_id: string) =>
  infiniteQueryOptions({
    queryKey: ["time", org_id, "expenses", project_id],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/expenses", {
          params: {
            path: { org_id },
            query: { project_id, limit: 50, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });

export const toBillQuery = (org_id: string, through_on: string) =>
  queryOptions({
    queryKey: ["time", org_id, "to-bill", through_on],
    queryFn: async () =>
      (
        await data(
          api.GET("/v1/orgs/{org_id}/billing", {
            params: { path: { org_id }, query: { through_on } },
          }),
        )
      ).items,
    ...SLOW,
  });

export const exportsQuery = (org_id: string) =>
  infiniteQueryOptions({
    queryKey: ["time", org_id, "exports"],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/exports/billing", {
          params: { path: { org_id }, query: { limit: 20, ...(cursor ? { cursor } : {}) } },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
