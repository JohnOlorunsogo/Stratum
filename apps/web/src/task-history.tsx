/** Who changed what on a task, newest first. */
import { type Change, type CustomField, data } from "@stratum/api-client";
import { Button } from "@stratum/ui";
import { Mark } from "@stratum/ui/art";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { sayValue } from "./custom-fields.tsx";
import { api } from "./data.ts";
import { when } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { inWords, type Names, nameOfField } from "./task-words.tsx";

interface Props {
  org: string;
  task: { id: string; version: number };
  names: Names;
}

export function TaskHistory({ org, task, names }: Props) {
  const list = useInfiniteQuery({
    queryKey: ["task", org, task.id, "history", task.version],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/tasks/{task_id}/history", {
          params: {
            path: { org_id: org, task_id: task.id },
            query: { limit: 30, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    placeholderData: keepPreviousData,
  });
  // Changes saved together share their moment
  const moments: Change[][] = [];
  for (const change of list.data?.pages.flatMap((p) => p.items) ?? []) {
    const last = moments.at(-1);
    if (last?.[0]?.at === change.at && last[0].actor_id === change.actor_id) last.push(change);
    else moments.push([change]);
  }
  if (list.isError && !list.data) return <p role="alert">The history could not be loaded.</p>;
  return (
    <>
      {list.isPending && <p role="status">Loading the history</p>}
      <ol className="history" aria-label="History">
        {moments.map((changes) => {
          const actorId = changes[0]?.actor_id;
          const actorName = actorId ? names.nameOf(actorId) : "Stratum";
          const faceName = actorId ? (names.realNameOf ?? names.nameOf)(actorId) : "Stratum";
          return (
            <li key={changes[0]?.id}>
              <span className="history-node" aria-hidden="true">
                {actorId ? (
                  <PersonFace id={actorId} name={faceName} size={24} />
                ) : (
                  <Mark size={24} />
                )}
              </span>
              <div className="history-body">
                <p className="quiet">
                  <strong>{actorName}</strong>, {when(changes[0]?.at ?? "")}
                </p>
                {changes.map((c) => (
                  <Line key={c.id} change={c} names={names} />
                ))}
              </div>
            </li>
          );
        })}
      </ol>
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
    </>
  );
}

const ONCE: Record<string, string> = {
  created: "Created the task",
  trashed: "Deleted the task",
  restored: "Restored the task",
};

function Line({ change, names }: { change: Change; names: Names }) {
  const { field, before, after } = change;
  if (field in ONCE) return <p>{ONCE[field]}</p>;
  if (change.hidden) {
    const name = field === "custom" ? "A field" : nameOfField(field, names);
    return <p className="quiet">{name} changed, in a project you cannot open</p>;
  }
  if (field === "custom") {
    // With the field as it was then, because it can have changed or gone since
    const [was, is] = [before, after] as unknown as { field: CustomField; value: unknown }[];
    if (!was || !is) return null;
    return (
      <p className="history-line">
        {is.field.name}: <span className="was">{sayValue(is.field, was.value, names.nameOf)}</span>{" "}
        <span aria-hidden="true">→</span>
        <span className="visually-hidden"> became </span>{" "}
        {sayValue(is.field, is.value, names.nameOf)}
      </p>
    );
  }
  const name = nameOfField(field, names);
  if (field === "description") {
    return (
      <details>
        <summary>{name} changed</summary>
        <div className="versions">
          <p className="quiet">Before</p>
          {inWords(field, before, names)}
          <p className="quiet">After</p>
          {inWords(field, after, names)}
        </div>
      </details>
    );
  }
  return (
    <p className="history-line">
      {name}: <span className="was">{inWords(field, before, names)}</span>{" "}
      <span aria-hidden="true">→</span>
      <span className="visually-hidden"> became </span> {inWords(field, after, names)}
    </p>
  );
}
