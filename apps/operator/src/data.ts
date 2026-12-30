import { ApiError, conventions, data } from "@stratum/api-client";
import type { paths } from "@stratum/api-client/console";
import { QueryClient, queryOptions } from "@tanstack/react-query";
import createClient from "openapi-fetch";

export const api = createClient<paths>();
api.use(conventions);

export const queries = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 5_000 } },
});

/** Null: nobody is signed in. */
export const meQuery = queryOptions({
  queryKey: ["me"],
  queryFn: async () => {
    try {
      return await data(api.GET("/api/me"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return null;
      throw e;
    }
  },
  staleTime: 60_000,
});

/** The hour is over, or someone ended it. What was on screen goes with it. */
export function leave() {
  // First, because this is what takes the screen away. Clearing all would leave it standing
  queries.setQueryData(meQuery.queryKey, null);
  queries.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
}
queries.getQueryCache().subscribe(({ type, query }) => {
  const e = query.state.error;
  if (type === "updated" && e instanceof ApiError && e.code === "sign_in_required") leave();
});

export type Status = "held" | "active" | "suspended" | "closing" | "closed";

export const findQuery = (q: string, status: Status | "all") =>
  queryOptions({
    queryKey: ["organizations", q, status],
    queryFn: () =>
      data(
        api.GET("/api/organizations", {
          params: { query: { q, ...(status === "all" ? {} : { status }) } },
        }),
      ),
    placeholderData: (before) => before,
  });

export const organizationQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["organization", org_id],
    queryFn: () => data(api.GET("/api/organizations/{org_id}", { params: { path: { org_id } } })),
    refetchInterval: 30_000,
  });

export const tablesQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["tables"],
    queryFn: () =>
      data(api.GET("/api/organizations/{org_id}/tables", { params: { path: { org_id } } })),
    staleTime: Number.POSITIVE_INFINITY,
  });

export const aiQuery = queryOptions({
  queryKey: ["ai"],
  queryFn: () => data(api.GET("/api/ai")),
  refetchInterval: 15_000,
});

export const healthQuery = queryOptions({
  queryKey: ["health"],
  queryFn: () => data(api.GET("/api/health")),
  refetchInterval: 15_000,
});
