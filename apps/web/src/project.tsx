import { ApiError, newKey, type Person, type ProjectView } from "@stratum/api-client";
import { Button, Input, Notice } from "@stratum/ui";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { type FormEvent, useCallback, useMemo, useRef, useState } from "react";
import {
  createTask,
  membersQuery,
  meQuery,
  projectPeopleQuery,
  projectQuery,
  tasksQuery,
  useLiveProject,
  useLiveState,
} from "./data.ts";
import { outline } from "./outline.ts";
import { TaskPanel } from "./task-panel.tsx";
import { BesideRows, TaskTable } from "./task-table.tsx";

/** The board's code, only for those who open one. Not through Suspense: after its placeholder React
 * holds the real thing back for up to 300 ms. */
export const boardQuery = queryOptions({
  queryKey: ["code", "board"],
  queryFn: async () => ({ TaskBoard: (await import("./board.tsx")).TaskBoard }),
  staleTime: Number.POSITIVE_INFINITY,
});

/** Guests cannot list the organization, but they can see who is on a project with them. */
export const nameIn = (id: string | null | undefined, ...lists: (Person[] | undefined)[]) =>
  lists.flatMap((l) => l ?? []).find((p) => p.user_id === id)?.name ?? "Someone";

export function ProjectPage({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const revised = useLiveProject(org, project, me.user.id);
  const view = useQuery(projectQuery(org, project));
  const tasks = useQuery(tasksQuery(org, project));
  const members = useQuery(membersQuery(org));
  const { data: on } = useQuery(projectPeopleQuery(org, project));
  const { task: openId, show } = useSearch({ from: "/o/$org/p/$project" });
  const { data: board } = useQuery({ ...boardQuery, enabled: show === "board" });
  const navigate = useNavigate({ from: "/o/$org/p/$project" });
  const people = on?.people;
  // The same function until a name changes: rows are drawn again whenever it differs
  const nameOf = useCallback(
    (id: string | null | undefined) =>
      id === me.user.id ? "You" : nameIn(id, members.data, people),
    [me.user.id, members.data, people],
  );

  const sorted = useMemo(() => outline(tasks.data ?? []), [tasks.data]);

  const failed = view.error ?? tasks.error;
  // Access can end while the page is open. Then what is on screen must go too.
  if (
    failed &&
    (!view.data || !tasks.data || (failed instanceof ApiError && failed.status === 404))
  )
    throw failed;
  if (!view.data || !tasks.data) return <Loading />;

  const open = (task?: string) =>
    void navigate({
      search: { ...(task ? { task } : {}), ...(show ? { show } : {}) },
      replace: true,
      // The list stays where it is
      resetScroll: false,
    });
  const opened = tasks.data.find((t) => t.id === openId);
  function close() {
    // Back to the row it was opened from, so a keyboard user keeps their place
    document.querySelector<HTMLElement>(`:is(.tasks, .board) [data-key="${opened?.id}"]`)?.focus();
    open();
  }

  return (
    <div className="project" data-panel={opened ? "" : undefined} data-show={show}>
      <section aria-labelledby="project-name" className="sheet">
        <ProjectHead org={org} view={view.data} />
        <div className="tools">
          {view.data.actions.includes("can_create_task") && <NewTask org={org} project={project} />}
          <Ways org={org} project={project} />
        </div>
        <BesideRows
          value={{
            changedBy: (id) => {
              const r = revised.get(id);
              return r ? nameOf(r.by) : null;
            },
            levels: sorted.levels,
          }}
        >
          {show !== "board" ? (
            <TaskTable view={view.data} tasks={sorted.tasks} nameOf={nameOf} onOpen={open} />
          ) : (
            board && (
              <board.TaskBoard
                org={org}
                view={view.data}
                tasks={tasks.data}
                me={me.user.id}
                nameOf={nameOf}
                onOpen={open}
              />
            )
          )}
        </BesideRows>
      </section>
      {opened && (
        <TaskPanel
          key={opened.id}
          org={org}
          view={view.data}
          task={opened}
          tasks={sorted.tasks}
          levels={sorted.levels}
          me={me.user.id}
          people={on?.people ?? []}
          nameOf={nameOf}
          onOpen={open}
          onClose={close}
        />
      )}
    </div>
  );
}

/** Two ways to see the same tasks. */
function Ways({ org, project }: { org: string; project: string }) {
  const to = { to: "/o/$org/p/$project", params: { org, project } } as const;
  return (
    <nav aria-label="Show tasks as" className="ways">
      <Link
        {...to}
        search={({ task }) => (task ? { task } : {})}
        activeOptions={{ exact: true, includeSearch: true }}
      >
        List
      </Link>
      <Link
        {...to}
        search={({ task }) => ({ ...(task ? { task } : {}), show: "board" })}
        activeOptions={{ exact: true, includeSearch: true }}
      >
        Board
      </Link>
    </nav>
  );
}

/** The title block on each page of a project, and the way between them. */
export function ProjectHead({ org, view }: { org: string; view: ProjectView }) {
  const params = { org, project: view.id };
  return (
    <>
      <title>{`${view.name} · Stratum`}</title>
      <header className="sheet-head">
        <span className="code">{view.code}</span>
        <h1 id="project-name">{view.name}</h1>
        <LiveNote />
      </header>
      <nav aria-label="Project" className="leaves">
        <Link
          to="/o/$org/p/$project"
          params={params}
          activeOptions={{ exact: true, includeSearch: false }}
        >
          Tasks
        </Link>
        <Link to="/o/$org/p/$project/overview" params={params}>
          Overview
        </Link>
        <Link to="/o/$org/p/$project/members" params={params}>
          Members
        </Link>
        {view.actions.includes("can_trash_own_task") && (
          <Link to="/o/$org/p/$project/trash" params={params}>
            Trash
          </Link>
        )}
        {(view.actions.includes("can_edit_any_task") || view.actions.includes("can_manage")) && (
          <Link to="/o/$org/p/$project/setup" params={params}>
            Setup
          </Link>
        )}
      </nav>
      {view.archived_at && (
        <Notice>
          <p>This project is archived. You can read it but not change it.</p>
        </Notice>
      )}
    </>
  );
}

export function LiveNote() {
  const state = useLiveState();
  return (
    <p className="live" data-state={state} role="status">
      {state === "live" && "Live"}
      {state === "polling" && "Reconnecting. Refreshing every 30 seconds"}
    </p>
  );
}

function NewTask({ org, project }: { org: string; project: string }) {
  const [title, setTitle] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Kept until the task is saved, so pressing Add again after a lost reply cannot make a second one
  const attempt = useRef<{ title: string; key: string }>({ title: "", key: "" });
  const input = useRef<HTMLInputElement>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    const wanted = title.trim();
    if (!wanted || busy) return;
    if (attempt.current.title !== wanted) attempt.current = { title: wanted, key: newKey() };
    setBusy(true);
    setProblem(null);
    try {
      await createTask(org, project, wanted, attempt.current.key);
      attempt.current = { title: "", key: "" };
      setTitle("");
      input.current?.focus();
    } catch (e) {
      setProblem(e instanceof ApiError ? e.message : "Not saved: the server did not answer");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={add} className="new-task">
      <Input
        ref={input}
        aria-label="New task title"
        placeholder="Add a task"
        value={title}
        maxLength={500}
        onChange={(e) => setTitle(e.target.value)}
      />
      <Button type="submit" isDisabled={!title.trim() || busy}>
        Add task
      </Button>
      {problem && (
        <Notice tone="problem">
          <p>{problem}</p>
        </Notice>
      )}
    </form>
  );
}

export function Loading({ what = "the project" }: { what?: string }) {
  return (
    <div className="project">
      <section className="sheet" aria-busy="true">
        <p className="visually-hidden" role="status">
          Loading {what}
        </p>
        <div className="ghost ghost-title" />
        {[72, 54, 63, 47, 58].map((w) => (
          <div key={w} className="ghost" style={{ width: `${w}%` }} />
        ))}
      </section>
    </div>
  );
}
