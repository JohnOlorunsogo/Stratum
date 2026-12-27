/** Comments, and what happened in a project. */
import { data } from "@stratum/api-client";
import type { Named } from "@stratum/ui";
import { infiniteQueryOptions, queryOptions, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import type { TopicChoice } from "./activity-words.ts";
import { api, membersQuery, projectPeopleQuery, queries, teamsQuery } from "./data.ts";

/** What comments are about: one of these. */
export type Place = { task_id: string } | { project_id: string } | { file_id: string };
export const keyOf = (place: Place) => Object.values(place)[0] as string;

export const commentsQuery = (org_id: string, place: Place) =>
  infiniteQueryOptions({
    queryKey: ["comments", org_id, keyOf(place)],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/comments", {
          params: {
            path: { org_id },
            query: { ...place, limit: 30, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
export const reloadComments = (org: string) =>
  queries.invalidateQueries({ queryKey: ["comments", org] });

export const activityQuery = (
  org_id: string,
  project_id: string,
  filter: { user_id?: string; topic?: Exclude<TopicChoice, "all"> },
) =>
  infiniteQueryOptions({
    queryKey: ["activity", org_id, project_id, filter],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/activity", {
          params: {
            path: { org_id, project_id },
            query: { ...filter, limit: 30, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    // In case the writing of it falls behind
    refetchInterval: 30_000,
  });

/** The newest in all projects someone is on. */
export const recentQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["activity", org_id, "recent"],
    queryFn: async () =>
      (await data(api.GET("/v1/orgs/{org_id}/recent-activity", { params: { path: { org_id } } })))
        .items,
    refetchInterval: 30_000,
  });

/** Everyone who can be named. A guest cannot list the organization, so to them it is the project. */
export function useNameable(org: string, project: string): Named[] {
  const { data: members } = useQuery(membersQuery(org));
  const { data: teams } = useQuery(teamsQuery(org));
  const { data: on } = useQuery(projectPeopleQuery(org, project));
  return useMemo(() => {
    const people = [...(on?.people ?? []), ...(members ?? [])];
    const byId = new Map(people.map((p) => [p.user_id, p.name]));
    return [
      ...[...byId].map(([id, name]) => ({ kind: "user" as const, id, name })),
      ...(teams ?? []).map((t) => ({ kind: "team" as const, id: t.id, name: t.name })),
    ].sort((a, b) => a.name.localeCompare(b.name));
  }, [members, teams, on]);
}
