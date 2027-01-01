/** What the screens about AI load, and how they hear that a request went on. */
import { ApiError, data } from "@stratum/api-client";
import { queryOptions, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api, queries } from "./data.ts";
import { live, MINE } from "./live.ts";

const at = (org_id: string) => ({ path: { org_id } });

// --- for administrators ---------------------------------------------------------

export const aiSettingQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["ai", org_id, "setting"],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/ai/setting", { params: at(org_id) })),
  });

export const connectionsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["ai", org_id, "connections"],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/ai/connections", { params: at(org_id) })),
    // A test takes minutes, and nothing announces its end
    refetchInterval: (q) => (q.state.data?.items.some((c) => c.test.testing) ? 3_000 : false),
  });

export const usageQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["ai", org_id, "usage"],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/ai/usage", { params: at(org_id) })),
  });

/** With `me`, which says whether anything can be asked of AI. */
export const reloadAi = (org: string) =>
  Promise.all([
    queries.invalidateQueries({ queryKey: ["ai", org] }),
    queries.invalidateQueries({ queryKey: ["me"] }),
  ]);

// --- for who asks ---------------------------------------------------------------

const asked = (org: string) => ["ai-asked", org];

/** What someone asked for in a project before, and has not settled yet. */
export const unsettledQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: [...asked(org_id), "unsettled", project_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/ai/runs", { params: { ...at(org_id), query: { project_id } } }),
      ),
  });

export const runQuery = (org_id: string, run_id: string) =>
  queryOptions({
    queryKey: [...asked(org_id), "run", run_id],
    queryFn: () =>
      unlessOff(() =>
        data(
          api.GET("/v1/orgs/{org_id}/ai/runs/{run_id}", { params: { path: { org_id, run_id } } }),
        ),
      ),
    // It is announced when it ends. This is for a connection that is down
    refetchInterval: (q) => (q.state.data?.ended_at === null ? 5_000 : false),
  });

export const factsQuery = (org_id: string, run_id: string) =>
  queryOptions({
    queryKey: [...asked(org_id), "facts", run_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/ai/runs/{run_id}/facts", {
          params: { path: { org_id, run_id } },
        }),
      ),
  });

export const proposalQuery = (org_id: string, proposal_id: string) =>
  queryOptions({
    queryKey: [...asked(org_id), "proposal", proposal_id],
    queryFn: () =>
      unlessOff(() =>
        data(
          api.GET("/v1/orgs/{org_id}/ai/proposals/{proposal_id}", {
            params: { path: { org_id, proposal_id } },
          }),
        ),
      ),
  });

export const reloadAsked = (org: string) => queries.invalidateQueries({ queryKey: asked(org) });

/** Requests end, and drafts are settled on another screen. */
export function useLiveAsked(org: string): void {
  const client = useQueryClient();
  useEffect(() => {
    const reload = () => void client.invalidateQueries({ queryKey: asked(org) });
    return live.listen(org, MINE, {
      onChange: (c) => c.type === "ai.run.changed" && reload(),
      onReload: reload,
    });
  }, [client, org]);
}

/** Someone switched AI off since this screen was drawn: then it has to go from it. */
export async function unlessOff<T>(ask: () => Promise<T>): Promise<T> {
  try {
    return await ask();
  } catch (e) {
    if (e instanceof ApiError && e.code === "ai_off")
      void queries.invalidateQueries({ queryKey: ["me"] });
    throw e;
  }
}
