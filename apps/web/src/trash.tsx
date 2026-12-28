/** Deleted tasks, until they are restored or 30 days have passed. */
import { data, type Trashed } from "@stratum/api-client";
import { Button } from "@stratum/ui";
import { infiniteQueryOptions, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "./action.ts";
import {
  api,
  membersQuery,
  meQuery,
  projectPeopleQuery,
  projectQuery,
  queries,
  saveTask,
  tasksQuery,
  useLiveProject,
} from "./data.ts";
import { Empty, Problem, when } from "./parts.tsx";
import { Loading, nameIn, ProjectHead } from "./project.tsx";

const trashQuery = (org_id: string, project_id: string) =>
  infiniteQueryOptions({
    queryKey: ["project", org_id, project_id, "trash"],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/trash", {
          params: { path: { org_id, project_id }, query: cursor ? { cursor } : {} },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    // Always as it is now: what is here may have been restored by someone else
    staleTime: 0,
  });

export function Trash({ org, project }: { org: string; project: string }) {
  const { data: me } = useQuery(meQuery);
  useLiveProject(org, project, me?.user.id ?? "");
  const { data: view, error } = useQuery(projectQuery(org, project));
  const list = useInfiniteQuery(trashQuery(org, project));
  const { data: on } = useQuery(projectPeopleQuery(org, project));
  const { data: members } = useQuery(membersQuery(org));
  const [said, setSaid] = useState("");
  const { busy, problem, run } = useAction();
  const failed = error ?? (list.data ? null : list.error);
  if (failed) throw failed;
  if (!view || !list.data) return <Loading />;
  const trash = list.data.pages.flatMap((p) => p.items);
  const nameOf = (id: string) => (id === me?.user.id ? "you" : nameIn(id, members, on?.people));

  const restore = (task: Trashed) =>
    run(async () => {
      const back = await data(
        api.POST("/v1/orgs/{org_id}/tasks/{task_id}/restore", {
          params: { path: { org_id: org, task_id: task.id } },
        }),
      );
      saveTask(org, back);
      setSaid(`${view.code}-${task.number} is back in the project`);
      await Promise.all([
        queries.invalidateQueries({ queryKey: trashQuery(org, project).queryKey }),
        // Its subtasks came back with it
        queries.invalidateQueries({ queryKey: tasksQuery(org, project).queryKey }),
      ]);
    });

  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view} page="Trash" />
      <p className="lead">
        Deleted tasks stay here for 30 days. Then they are removed for good.
        {!view.actions.includes("can_trash_any_task") && " You see the ones you deleted."}
      </p>
      <p role="status" className="quiet">
        {said}
      </p>
      <Problem>{problem}</Problem>
      {trash.length === 0 ? (
        <Empty scene="trash-empty" title="The trash is empty" />
      ) : (
        <div className="lines-pane">
          <ul className="lines" aria-label="Deleted tasks">
            {trash.map((t) => (
              <li key={t.id}>
                <div>
                  <p className="line-title">
                    <span className="code">
                      {view.code}-{t.number}
                    </span>{" "}
                    {t.title}
                  </p>
                  <p className="quiet">
                    {t.subtasks > 0 && `With ${t.subtasks} subtask${t.subtasks === 1 ? "" : "s"}. `}
                    Deleted by {nameOf(t.deleted_by)}, {when(t.deleted_at)}
                  </p>
                </div>
                <Button
                  aria-label={`Restore ${t.title}`}
                  tip="Back into the project as it was, with the subtasks deleted along with it"
                  isDisabled={busy || view.archived_at !== null}
                  onPress={() => void restore(t)}
                >
                  Restore
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
    </section>
  );
}
