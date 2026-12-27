/** What clients see of a project, and what the team asks of them. */
import { data } from "@stratum/api-client";
import { queryOptions, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api, everything, queries } from "./data.ts";
import { live, MINE } from "./live.ts";

// Clients have no channel of their own for what changes in a project
const SLOW = { refetchInterval: 30_000 };

/** The projects someone is the client of. */
export const portalsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["portal", org_id, "list"],
    queryFn: async () =>
      (await data(api.GET("/v1/orgs/{org_id}/portal/projects", { params: { path: { org_id } } })))
        .items,
    // Right after someone joined, their project is opened to them a moment later
    refetchInterval: ({ state }) =>
      state.data?.length === 0 && state.dataUpdateCount < 20 ? 1_000 : 30_000,
  });

/** One project as its clients see it. The team gets the same answer. */
export const portalQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["portal", org_id, project_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/portal/projects/{project_id}", {
          params: { path: { org_id, project_id } },
        }),
      ),
    ...SLOW,
  });

export const portalPicturesQuery = (
  org_id: string,
  project_id: string,
  file_id: string,
  number: number,
) =>
  queryOptions({
    queryKey: ["portal-pictures", org_id, project_id, file_id, number],
    queryFn: async () =>
      (
        await data(
          api.GET(
            "/v1/orgs/{org_id}/portal/projects/{project_id}/files/{file_id}/versions/{number}/pictures",
            { params: { path: { org_id, project_id, file_id, number } } },
          ),
        )
      ).items,
    // The links stop working after 15 minutes
    staleTime: 10 * 60_000,
    refetchInterval: 10 * 60_000,
  });

export async function savePortalFile(
  org_id: string,
  project_id: string,
  file_id: string,
  number: number,
): Promise<void> {
  const { url } = await data(
    api.GET(
      "/v1/orgs/{org_id}/portal/projects/{project_id}/files/{file_id}/versions/{number}/link",
      {
        params: { path: { org_id, project_id, file_id, number } },
      },
    ),
  );
  const link = document.createElement("a");
  link.href = url;
  link.click();
}

export const reloadPortal = (org: string) =>
  queries.invalidateQueries({ queryKey: ["portal", org] });

/** A client hears of what concerns them through their own notices. */
export function useLivePortal(org: string): void {
  const client = useQueryClient();
  useEffect(() => {
    const reload = () => void client.invalidateQueries({ queryKey: ["portal", org] });
    return live.listen(org, MINE, { onChange: reload, onReload: reload });
  }, [client, org]);
}

// --- for the team -------------------------------------------------------------

/** Under the project's own key, so whatever reloads the project reloads these too. */
export const approvalsQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id, "approvals"],
    queryFn: () =>
      everything((cursor) =>
        data(
          api.GET("/v1/orgs/{org_id}/projects/{project_id}/approvals", {
            params: {
              path: { org_id, project_id },
              query: { limit: 200, ...(cursor ? { cursor } : {}) },
            },
          }),
        ),
      ),
  });

export const projectClientsQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id, "clients"],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/clients", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

/** After the team shared, asked or invited. */
export const reloadClientSide = (org: string, project: string) =>
  Promise.all([
    queries.invalidateQueries({ queryKey: ["project", org, project] }),
    queries.invalidateQueries({ queryKey: ["portal", org, project] }),
    queries.invalidateQueries({ queryKey: ["files", org] }),
  ]);
