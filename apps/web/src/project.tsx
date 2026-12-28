import { ApiError, newKey, type Person, type ProjectView, type Task } from "@stratum/api-client";
import { Button, Input, Notice, Tip } from "@stratum/ui";
import { Glyph, type GlyphName } from "@stratum/ui/art";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { type FormEvent, useCallback, useMemo, useRef, useState } from "react";
import { words } from "./action.ts";
import { BudgetAlert } from "./budget-alert.tsx";
import { BulkBar } from "./bulk-bar.tsx";
import {
  createTask,
  matchingQuery,
  membersQuery,
  meQuery,
  projectPeopleQuery,
  projectQuery,
  tasksQuery,
  useLiveProject,
  useLiveState,
  viewsQuery,
} from "./data.ts";
import { useOpenInSight } from "./in-sight.ts";
import {
  groupsOf,
  isShow,
  type Look,
  narrows,
  readLook,
  type Show,
  sameLook,
  USUAL,
} from "./look.ts";
import { outline } from "./outline.ts";
import { Empty } from "./parts.tsx";
import { TaskPanel } from "./task-panel.tsx";
import { BesideRows, TaskTable } from "./task-table.tsx";
import { ViewBar } from "./view-bar.tsx";

/** The board's code, only for those who open one. Not through Suspense: after its placeholder React
 * holds the real thing back for up to 300 ms. */
export const boardQuery = queryOptions({
  queryKey: ["code", "board"],
  queryFn: async () => ({ TaskBoard: (await import("./board.tsx")).TaskBoard }),
  staleTime: Number.POSITIVE_INFINITY,
});

export const ganttQuery = queryOptions({
  queryKey: ["code", "gantt"],
  queryFn: async () => ({ PlanView: (await import("./plan-view.tsx")).PlanView }),
  staleTime: Number.POSITIVE_INFINITY,
});

export const calendarQuery = queryOptions({
  queryKey: ["code", "calendar"],
  queryFn: async () => ({ CalendarView: (await import("./calendar-view.tsx")).CalendarView }),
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
  const search = useSearch({ from: "/o/$org/p/$project" });
  const { task: openId, show } = search;
  const { data: board } = useQuery({ ...boardQuery, enabled: show === "board" });
  const { data: gantt } = useQuery({ ...ganttQuery, enabled: show === "gantt" });
  const { data: calendar } = useQuery({ ...calendarQuery, enabled: show === "calendar" });
  const navigate = useNavigate({ from: "/o/$org/p/$project" });
  const people = on?.people;
  // The same function until a name changes: rows are drawn again whenever it differs
  const nameOf = useCallback(
    (id: string | null | undefined) =>
      id === me.user.id ? "You" : nameIn(id, members.data, people),
    [me.user.id, members.data, people],
  );
  const realNameOf = useCallback(
    (id: string | null | undefined) =>
      id === me.user.id ? me.user.name : nameIn(id, members.data, people),
    [me.user.id, me.user.name, members.data, people],
  );

  const views = useQuery(viewsQuery(org, project));
  const saved = views.data?.find((v) => v.id === search.view);
  const look = useMemo(
    () => search.look ?? (saved ? readLook(saved.settings) : {}),
    [search.look, saved],
  );
  const asks = narrows(look) || (look.sort !== undefined && show !== "board");
  const matching = useQuery({ ...matchingQuery(org, project, look), enabled: asks });
  const [added, setAdded] = useState<Task | null>(null);
  const [ticked, setTicked] = useState<Set<string>>(new Set());

  const sorted = useMemo(() => outline(tasks.data ?? []), [tasks.data]);
  /** What the look shows, in its order. */
  const shown = useMemo(() => {
    if (!asks) return tasks.data ?? [];
    const known = new Map(tasks.data?.map((t) => [t.id, t]));
    const found = (matching.data ?? []).flatMap((id) => known.get(id) ?? []);
    // A board keeps its cards in the order of the plan
    return show === "board" ? (tasks.data ?? []).filter((t) => found.includes(t)) : found;
  }, [asks, tasks.data, matching.data, show]);
  const list = useMemo(() => {
    const parts =
      look.group && view.data
        ? groupsOf(shown, look.group, view.data, nameOf)
        : shown.length > 0
          ? [{ id: "all", text: "", tasks: shown }]
          : [];
    // Subtasks follow their parent only in the order of the plan
    if (look.sort) return { groups: parts, levels: new Map<string, number>() };
    const outlined = parts.map((g) => ({ ...g, ...outline(g.tasks) }));
    return { groups: outlined, levels: new Map(outlined.flatMap((g) => [...g.levels])) };
  }, [shown, look, view.data, nameOf]);

  // Only what is on screen: nobody should change a task that a filter hides from them
  const chosen = useMemo(() => shown.filter((t) => ticked.has(t.id)), [shown, ticked]);
  const picked = useMemo(() => new Set(chosen.map((t) => t.id)), [chosen]);

  const failed = view.error ?? tasks.error;
  // Access can end while the page is open. Then what is on screen must go too.
  if (
    failed &&
    (!view.data || !tasks.data || (failed instanceof ApiError && failed.status === 404))
  )
    throw failed;
  if (!view.data || !tasks.data) return <Loading />;

  const picks = view.data.actions.includes("can_edit_own_task");
  // A saved view waits for what it says
  if (search.view && !search.look && views.isPending) return <Loading />;
  const go = (change: { [K in keyof typeof search]?: (typeof search)[K] | undefined }) =>
    void navigate({
      search: (now) =>
        Object.fromEntries(
          Object.entries({ ...now, ...change }).filter(([, v]) => v !== undefined),
        ),
      replace: true,
      // The list stays where it is
      resetScroll: false,
    });
  const open = (task?: string) => go({ task, comment: undefined });
  const setLook = (next: Look) => {
    const asSaved = sameLook(next, saved ? readLook(saved.settings) : {});
    go({ look: asSaved ? undefined : next });
  };
  // With its filter answered, a new task that does not match would seem lost
  const lost =
    added && asks && !matching.isFetching && !matching.data?.includes(added.id) ? added : null;
  const opened = tasks.data.find((t) => t.id === openId);
  function close() {
    // Back to the row it was opened from, so a keyboard user keeps their place
    document.querySelector<HTMLElement>(`:is(.tasks, .board) [data-key="${opened?.id}"]`)?.focus();
    open();
  }

  const empty = narrows(look) ? (
    <Empty scene="nothing-found" title="No task matches">
      <p>Change the filter above, or clear it.</p>
    </Empty>
  ) : (
    <Empty scene="tasks-none" title="No tasks yet">
      <p>
        Add the first piece of work above
        {view.data.actions.includes("can_create_task") && (
          <>
            , or{" "}
            <Link to="/o/$org/import" params={{ org }} search={{ project }}>
              import them from a spreadsheet
            </Link>
          </>
        )}
        .
      </p>
    </Empty>
  );

  return (
    <div className="project" data-panel={opened ? "" : undefined} data-show={show}>
      <section aria-labelledby="project-name" className="sheet">
        <ProjectHead org={org} view={view.data} page="Tasks" />
        <div className="tools">
          {view.data.actions.includes("can_create_task") && (
            <NewTask org={org} project={project} onAdded={setAdded} />
          )}
        </div>
        <ViewBar
          org={org}
          view={view.data}
          people={on?.people ?? []}
          nameOf={nameOf}
          show={show ?? "list"}
          look={look}
          saved={saved}
          views={views.data ?? []}
          count={
            matching.isPlaceholderData || !tasks.data ? null : [shown.length, tasks.data.length]
          }
          onLook={setLook}
          onView={(v) =>
            go({
              view: v?.id,
              look: undefined,
              ...(v ? { show: isShow(v.settings.show) ? v.settings.show : undefined } : {}),
            })
          }
        >
          <Ways org={org} project={project} />
        </ViewBar>
        {matching.error && asks && (
          <Notice tone="problem">
            <p>{words(matching.error)}</p>
          </Notice>
        )}
        {lost && (
          <Notice>
            <p>
              {view.data.code}-{lost.number} is added, but the filter hides it.
            </p>
          </Notice>
        )}
        <BesideRows
          value={{
            changedBy: (id) => {
              const r = revised.get(id);
              return r ? nameOf(r.by) : null;
            },
            levels: list.levels,
          }}
        >
          {show === "gantt" && gantt && (
            <gantt.PlanView
              org={org}
              view={view.data}
              groups={list.groups}
              tasks={tasks.data}
              onOpen={open}
              empty={empty}
            />
          )}
          {show === "calendar" && calendar && (
            <calendar.CalendarView
              org={org}
              view={view.data}
              tasks={shown}
              onOpen={open}
              empty={empty}
            />
          )}
          {/* The list says that it is empty only once that is certain */}
          {!show && (!asks || matching.data) && (
            <TaskTable
              view={view.data}
              groups={list.groups}
              chosen={look.columns ?? USUAL}
              sort={look.sort ?? null}
              openId={opened?.id}
              picked={picks ? picked : null}
              onPick={(ids) => setTicked(new Set(ids))}
              onSort={(sort) => setLook({ ...look, sort })}
              empty={empty}
              nameOf={nameOf}
              onOpen={open}
            />
          )}
          {show === "board" && board && (
            <board.TaskBoard
              org={org}
              view={view.data}
              tasks={shown}
              me={me.user.id}
              nameOf={nameOf}
              realNameOf={realNameOf}
              onOpen={open}
            />
          )}
        </BesideRows>
        {picks && !show && (
          <BulkBar
            org={org}
            view={view.data}
            tasks={chosen}
            people={on?.people ?? []}
            nameOf={nameOf}
            onClear={() => setTicked(new Set())}
          />
        )}
      </section>
      {opened && (
        <TaskPanel
          // A link to another comment opens it, even on the task that is open already
          key={`${opened.id} ${search.comment}`}
          comment={search.comment}
          org={org}
          view={view.data}
          task={opened}
          tasks={sorted.tasks}
          levels={sorted.levels}
          me={me.user.id}
          people={on?.people ?? []}
          nameOf={nameOf}
          realNameOf={realNameOf}
          onOpen={open}
          onClose={close}
        />
      )}
    </div>
  );
}

const WAYS: [Show | undefined, string, GlyphName, tip: string][] = [
  [
    undefined,
    "List",
    "list",
    "Choose columns, order and groups, and tick tasks to change many at once",
  ],
  [
    "board",
    "Board",
    "board",
    "A column for each status. Drag a card to change its status or place",
  ],
  ["gantt", "Gantt", "gantt", "Tasks as bars in time, with what waits for what"],
  ["calendar", "Calendar", "calendar", "Tasks on the day they are due, a month at a time"],
];

/** The ways to see the same tasks. */
function Ways({ org, project }: { org: string; project: string }) {
  return (
    <nav aria-label="Show tasks as" className="ways">
      {WAYS.map(([show, text, glyph, tip]) => (
        <Tip key={text} text={tip}>
          <Link
            to="/o/$org/p/$project"
            params={{ org, project }}
            search={({ show: _, ...rest }) => (show ? { ...rest, show } : rest)}
            activeOptions={{ exact: true, includeSearch: true }}
          >
            <Glyph name={glyph} size={16} />
            {text}
          </Link>
        </Tip>
      ))}
    </nav>
  );
}

/** The title block on each page of a project, and the way between them. */
export function ProjectHead({ org, view, page }: { org: string; view: ProjectView; page: string }) {
  const params = { org, project: view.id };
  const places = useRef<HTMLElement>(null);
  useOpenInSight(places);
  return (
    <>
      <title>{`${page} · ${view.name} · Stratum`}</title>
      <header className="sheet-head">
        <span className="code">{view.code}</span>
        <h1 id="project-name">{view.name}</h1>
        <LiveNote />
      </header>
      <nav aria-label="Project" className="leaves" ref={places}>
        <Tip text="The work itself, as a list, a board, a Gantt or a calendar">
          <Link
            to="/o/$org/p/$project"
            params={params}
            activeOptions={{ exact: true, includeSearch: false }}
          >
            <Glyph name="tasks" size={18} />
            Tasks
          </Link>
        </Tip>
        <Tip text="How the project is going, its dates, its lead and its client">
          <Link to="/o/$org/p/$project/overview" params={params}>
            <Glyph name="overview" size={18} />
            Overview
          </Link>
        </Tip>
        <Tip text="Every file of the project and of its tasks, with all versions">
          <Link to="/o/$org/p/$project/files" params={params}>
            <Glyph name="files" size={18} />
            Files
          </Link>
        </Tip>
        <Tip text="Talk about the project as a whole, and see who changed what">
          <Link to="/o/$org/p/$project/activity" params={params}>
            <Glyph name="activity" size={18} />
            Activity
          </Link>
        </Tip>
        {view.client_id && (
          <Tip text="What the client sees, what they were asked to approve, and who they are">
            <Link to="/o/$org/p/$project/client" params={params}>
              <Glyph name="clients" size={18} />
              Client
            </Link>
          </Tip>
        )}
        {view.actions.some((a) => a === "can_view_budget" || a === "can_log_time") && (
          <Tip
            text={
              view.actions.includes("can_view_budget")
                ? "What was agreed, what is used up, and the expenses"
                : "What you paid for this project, to be claimed back or billed"
            }
          >
            <Link to="/o/$org/p/$project/budget" params={params}>
              <Glyph name="budget" size={18} />
              {view.actions.includes("can_view_budget") ? "Budget" : "Expenses"}
            </Link>
          </Tip>
        )}
        <Tip text="Who is on the project, and what each of them may do">
          <Link to="/o/$org/p/$project/members" params={params}>
            <Glyph name="members" size={18} />
            Members
          </Link>
        </Tip>
        {view.actions.includes("can_trash_own_task") && (
          <Tip text="Deleted tasks. They can be restored for 30 days">
            <Link to="/o/$org/p/$project/trash" params={params}>
              <Glyph name="trash" size={18} />
              Trash
            </Link>
          </Tip>
        )}
        {(view.actions.includes("can_edit_any_task") || view.actions.includes("can_manage")) && (
          <Tip
            text={
              view.actions.includes("can_manage")
                ? "Statuses, fields and labels, and how to export, archive or delete the project"
                : "The labels of this project"
            }
          >
            <Link to="/o/$org/p/$project/setup" params={params}>
              <Glyph name="setup" size={18} />
              Setup
            </Link>
          </Tip>
        )}
      </nav>
      {view.archived_at && (
        <Notice>
          <p>This project is archived. You can read it but not change it.</p>
        </Notice>
      )}
      <BudgetAlert org={org} view={view} />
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

interface NewTaskProps {
  org: string;
  project: string;
  onAdded: (task: Task) => void;
}

function NewTask({ org, project, onAdded }: NewTaskProps) {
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
      onAdded(await createTask(org, project, wanted, attempt.current.key));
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
      <div className="new-task-box">
        <Glyph name="add" size={18} />
        <Input
          ref={input}
          aria-label="New task title"
          placeholder="Add a task"
          value={title}
          maxLength={500}
          onChange={(e) => setTitle(e.target.value)}
        />
        <Button
          type="submit"
          tip="Goes to the end of the plan, in the first open status, with you as its owner"
          isDisabled={!title.trim() || busy}
        >
          Add task
        </Button>
      </div>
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
