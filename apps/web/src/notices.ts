/** A person's own notices, and how they want to hear of things. */
import {
  ApiError,
  data,
  ifMatch,
  type KindsChange,
  type PreferencesChange,
  type PreferencesView,
} from "@stratum/api-client";
import {
  infiniteQueryOptions,
  queryOptions,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api, queries } from "./data.ts";
import { live, MINE } from "./live.ts";

export const noticesQuery = (org_id: string, unread: boolean) =>
  infiniteQueryOptions({
    queryKey: ["notices", org_id, "list", unread],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/notifications", {
          params: { path: { org_id }, query: { unread, limit: 30, ...(cursor ? { cursor } : {}) } },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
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
    refetchOnWindowFocus: true,
  });

export const preferencesQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["notice-preferences", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/notification-preferences", { params: { path: { org_id } } })),
    staleTime: Number.POSITIVE_INFINITY,
  });

type Read = { ids: string[] } | { about_id: string } | { until: string };

export async function readNotices(org_id: string, body: Read): Promise<void> {
  await data(
    api.POST("/v1/orgs/{org_id}/notifications/read", { params: { path: { org_id } }, body }),
  );
  await queries.invalidateQueries({ queryKey: ["notices", org_id] });
}

/** Keeps the count right while any page of the organization is open. */
export function useLiveNotices(org: string): void {
  const client = useQueryClient();
  useEffect(() => {
    const reload = () => void client.invalidateQueries({ queryKey: ["notices", org] });
    return live.listen(org, MINE, {
      onChange: (c) => c.type === "notices.changed" && reload(),
      onReload: reload,
    });
  }, [client, org]);
}

/** Whoever opens the thing itself does not need to be told of it any more. What happens to it later
 * is still news: they may have left it open and gone home. */
export function useSeen(org: string, about_id: string): void {
  const { data: unread } = useQuery(unreadQuery(org));
  const seen = useRef("");
  useEffect(() => {
    if (unread === undefined || seen.current === about_id) return;
    seen.current = about_id;
    // Nothing is lost when this fails: the notice stays
    if (unread > 0) void readNotices(org, { about_id }).catch(() => undefined);
  }, [org, about_id, unread]);
}

export async function savePreferences(
  org_id: string,
  now: PreferencesView,
  body: PreferencesChange,
): Promise<void> {
  const { queryKey } = preferencesQuery(org_id);
  try {
    queries.setQueryData(
      queryKey,
      await data(
        api.PATCH("/v1/orgs/{org_id}/notification-preferences", {
          params: { path: { org_id }, header: { "if-match": ifMatch(now.version) } },
          body,
        }),
      ),
    );
  } catch (e) {
    if (e instanceof ApiError && e.status === 412) await queries.invalidateQueries({ queryKey });
    throw e;
  }
}

export async function saveForProject(org_id: string, project_id: string, body: KindsChange) {
  queries.setQueryData(
    preferencesQuery(org_id).queryKey,
    await data(
      api.PUT("/v1/orgs/{org_id}/notification-preferences/projects/{project_id}", {
        params: { path: { org_id, project_id } },
        body,
      }),
    ),
  );
}

export async function forgetForProject(org_id: string, project_id: string): Promise<void> {
  await data(
    api.DELETE("/v1/orgs/{org_id}/notification-preferences/projects/{project_id}", {
      params: { path: { org_id, project_id } },
    }),
  );
  await queries.invalidateQueries({ queryKey: preferencesQuery(org_id).queryKey });
}

/** Until they choose, a person's clock is that of the first browser they come with. */
export function useZone(org: string): void {
  const { data: now } = useQuery(preferencesQuery(org));
  useEffect(() => {
    const { timeZone: zone } = Intl.DateTimeFormat().resolvedOptions();
    if (now?.version === 0 && zone && zone !== now.zone) {
      // A zone the server does not know, or another window that was faster: it stays as it is
      void savePreferences(org, now, { zone }).catch(() => undefined);
    }
  }, [org, now]);
}
