import { ApiError, newKey, type Person, type ProjectView, type Task } from "@stratum/api-client";
import { Button, Input, Notice, Revision, StatusMark } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import {
  createContext,
  type FormEvent,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
} from "react";
import { Cell, Column, Row, Table, TableBody, TableHeader } from "react-aria-components";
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

export const day = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
export const today = () => new Date().toLocaleDateString("en-CA");

/** Guests cannot list the organization, but they can see who is on a project with them. */
export const nameIn = (id: string | null | undefined, ...lists: (Person[] | undefined)[]) =>
  lists.flatMap((l) => l ?? []).find((p) => p.user_id === id)?.name ?? "Someone";

/** Who changed which task a moment ago, and how deep each one is. A context, so a new mark redraws
 * one cell and not the list. */
interface Beside {
  changedBy: (task: string) => string | null;
  levels: Map<string, number>;
}
const BesideRows = createContext<Beside>({ changedBy: () => null, levels: new Map() });

function Title({ task, view }: { task: Task; view: ProjectView }) {
  const { changedBy, levels } = useContext(BesideRows);
  const [by, level] = [changedBy(task.id), levels.get(task.id) ?? 1];
  return (
    <div className="title-line" data-level={level}>
      {level > 1 && <span className="visually-hidden">Subtask, level {level}: </span>}
      <span className="title">{task.title}</span>{" "}
      {task.children > 0 && (
        <span className="progress">
          {task.children_done} of {task.children} done
        </span>
      )}{" "}
      {view.labels
        .filter((l) => task.label_ids.includes(l.id))
        .map((l) => (
          <span key={l.id} className="tag">
            {l.name}
          </span>
        ))}{" "}
      {by && <Revision by={by} />}
    </div>
  );
}

export function ProjectPage({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const revised = useLiveProject(org, project, me.user.id);
  const view = useQuery(projectQuery(org, project));
  const tasks = useQuery(tasksQuery(org, project));
  const members = useQuery(membersQuery(org));
  const { data: on } = useQuery(projectPeopleQuery(org, project));
  const { task: openId } = useSearch({ from: "/o/$org/p/$project" });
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

  const open = (task?: string) => void navigate({ search: task ? { task } : {}, replace: true });
  const opened = tasks.data.find((t) => t.id === openId);
  function close() {
    // Back to the row it was opened from, so a keyboard user keeps their place
    document.querySelector<HTMLElement>(`.tasks [data-key="${opened?.id}"]`)?.focus();
    open();
  }

  return (
    <div className="project" data-panel={opened ? "" : undefined}>
      <section aria-labelledby="project-name" className="sheet">
        <ProjectHead org={org} view={view.data} />
        {view.data.actions.includes("can_create_task") && <NewTask org={org} project={project} />}
        <BesideRows
          value={{
            changedBy: (id) => {
              const r = revised.get(id);
              return r ? nameOf(r.by) : null;
            },
            levels: sorted.levels,
          }}
        >
          <TaskTable view={view.data} tasks={sorted.tasks} nameOf={nameOf} onOpen={open} />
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
        <Link to="/o/$org/p/$project" params={params} activeOptions={{ exact: true }}>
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

interface TaskTableProps {
  view: ProjectView;
  tasks: Task[];
  nameOf: (id: string | null | undefined) => string;
  onOpen: (task: string) => void;
}

function TaskTable({ view, tasks, nameOf, onOpen }: TaskTableProps) {
  const statuses = new Map(view.statuses.map((s) => [s.id, s]));
  return (
    <Table aria-label="Tasks" className="tasks" onRowAction={(id) => onOpen(String(id))}>
      <TableHeader>
        <Column className="col-number">No.</Column>
        <Column isRowHeader>Task</Column>
        <Column className="col-status">Status</Column>
        <Column className="col-owner">Owner</Column>
        <Column className="col-due">Due</Column>
      </TableHeader>
      <TableBody
        items={tasks}
        dependencies={[view, nameOf]}
        renderEmptyState={() => (
          <div className="empty">
            <h2>No tasks yet</h2>
            <p>Add the first piece of work above.</p>
          </div>
        )}
      >
        {(task) => {
          const status = statuses.get(task.status_id);
          const closed = status?.category === "done" || status?.category === "cancelled";
          const late = !closed && task.due_on !== null && task.due_on < today();
          return (
            <Row data-closed={closed || undefined}>
              <Cell className="col-number code">
                {view.code}-{task.number}
              </Cell>
              <Cell className="col-title">
                <Title task={task} view={view} />
              </Cell>
              <Cell className="col-status">
                {status && <StatusMark category={status.category} name={status.name} />}
              </Cell>
              <Cell className="col-owner">
                {task.owner_id ? nameOf(task.owner_id) : "No owner"}
              </Cell>
              <Cell className="col-due" data-late={late || undefined}>
                {task.due_on && day.format(new Date(task.due_on))}
                {late && " · late"}
              </Cell>
            </Row>
          );
        }}
      </TableBody>
    </Table>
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
