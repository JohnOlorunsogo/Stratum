/** The files of a project, as the server lists them. */
import { data, type FileView } from "@stratum/api-client";
import { infiniteQueryOptions, keepPreviousData, queryOptions } from "@tanstack/react-query";
import { api } from "./data.ts";

export const filesQuery = (
  org_id: string,
  project_id: string,
  narrow: { task_id?: string; q?: string } = {},
) =>
  infiniteQueryOptions({
    queryKey: ["files", org_id, "of", project_id, narrow],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/files", {
          params: {
            path: { org_id },
            query: { project_id, ...narrow, limit: 50, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    placeholderData: keepPreviousData,
  });

export const fileQuery = (org_id: string, file_id: string) =>
  queryOptions({
    queryKey: ["files", org_id, "one", file_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/files/{file_id}", { params: { path: { org_id, file_id } } })),
  });

export const versionsQuery = (org_id: string, file_id: string) =>
  queryOptions({
    queryKey: ["files", org_id, "versions", file_id],
    queryFn: async () =>
      (
        await data(
          api.GET("/v1/orgs/{org_id}/files/{file_id}/versions", {
            params: { path: { org_id, file_id } },
          }),
        )
      ).items,
  });

export const picturesQuery = (org_id: string, file_id: string, number: number) =>
  queryOptions({
    queryKey: ["file-pictures", org_id, file_id, number],
    queryFn: async () =>
      (
        await data(
          api.GET("/v1/orgs/{org_id}/files/{file_id}/versions/{number}/pictures", {
            params: { path: { org_id, file_id, number } },
          }),
        )
      ).items,
    // The links stop working after 15 minutes
    staleTime: 10 * 60_000,
    refetchInterval: 10 * 60_000,
  });

/** Asks for a link that works once the person wants it, and hands it to the browser to save. */
export async function save(
  org_id: string,
  file: Pick<FileView, "id">,
  number: number,
): Promise<void> {
  const { url } = await data(
    api.GET("/v1/orgs/{org_id}/files/{file_id}/versions/{number}/link", {
      params: { path: { org_id, file_id: file.id, number } },
    }),
  );
  const link = document.createElement("a");
  link.href = url;
  // The answer says it is to be saved, so this page stays
  link.click();
}
