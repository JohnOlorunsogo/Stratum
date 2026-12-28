import { data, ifMatch, type SharingChange } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { queryOptions } from "@tanstack/react-query";
import { api, queries } from "./data.ts";

/** Whose dashboard: their own, or for an owner also the one administrators get. */
export type Whose = "own" | "administrators";

const at = (org_id: string, whose: Whose) => ({
  path: { org_id },
  query: {
    today: today(),
    ...(whose === "administrators" ? { as_administrator: true } : {}),
  },
});
/** It is often left open on a second screen. */
const NOW_AND_THEN = { refetchInterval: 5 * 60_000 };

export const dashboardQuery = (org_id: string, whose: Whose) =>
  queryOptions({
    queryKey: ["dashboard", org_id, whose],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/dashboard", { params: at(org_id, whose) })),
    ...NOW_AND_THEN,
  });
export const dashboardMoneyQuery = (org_id: string, whose: Whose) =>
  queryOptions({
    queryKey: ["dashboard", org_id, whose, "money"],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/dashboard/money", { params: at(org_id, whose) })),
    ...NOW_AND_THEN,
  });

export const sharingQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["dashboard-sharing", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/dashboard/sharing", { params: { path: { org_id } } })),
  });

export async function changeSharing(org_id: string, version: number, body: SharingChange) {
  const now = await data(
    api.PATCH("/v1/orgs/{org_id}/dashboard/sharing", {
      params: { path: { org_id }, header: { "if-match": ifMatch(version) } },
      body,
    }),
  );
  queries.setQueryData(sharingQuery(org_id).queryKey, now);
  // An owner may look at it next
  queries.removeQueries({ queryKey: ["dashboard", org_id, "administrators"] });
  return now;
}
