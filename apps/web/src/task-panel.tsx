import {
  ApiError,
  newKey,
  type Person,
  type ProjectView,
  type Task,
  type TaskChange,
  type TaskDetail,
} from "@stratum/api-client";
import {
  Button,
  type Choice,
  DateInput,
  Field,
  Find,
  Input,
  Leaves,
  Notice,
  Pick,
  PickSome,
  RichText,
  type RichTextDoc,
  StatusMark,
} from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api, Clash, changeTask, createTask, dropTask, taskQuery } from "./data.ts";
import { readDuration, sayDuration } from "./duration.ts";
import { Problem, Sure } from "./parts.tsx";
import { TaskHistory } from "./task-history.tsx";
import { FIELDS, inWords, type Names, PRIORITY } from "./task-words.tsx";

const Editor = lazy(() => import("@stratum/ui/editor").then((m) => ({ default: m.Editor })));

const PRIORITIES: Choice<"0" | "1" | "2" | "3">[] = PRIORITY.map((text, i) => ({
  id: String(i) as "0",
  text,
}));
/** TypeScript's own Pick, which the control of that name hides here. */
type Pick_<T, K extends keyof T> = { [P in K]: T[P] };
const NOBODY = "nobody";
const MAX_LEVELS = 3;

interface Props {
  org: string;
  view: ProjectView;
  task: Task;
  tasks: Task[];
  /** How deep each task is. */
  levels: Map<string, number>;
  me: string;
  /** Who can be given the task. */
  people: Person[];
  nameOf: (id: string | null | undefined) => string;
  onOpen: (task: string) => void;
  onClose: () => void;
}

export function TaskPanel(props: Props) {
  const { org, view, task, tasks, levels, me, people, nameOf, onOpen, onClose } = props;
  const [title, setTitle] = useState(task.title);
  // The task as it was when typing began. Saving against a newer one would hide a conflict.
  const base = useRef<Task | null>(null);
  const [clash, setClash] = useState<{ from: Task; current: Task; change: TaskChange } | null>(
    null,
  );
  const [deleting, setDeleting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);
  // For a frame after a menu closes, focus is on the page body, outside the panel
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && e.target === document.body) onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);
  // Follow other people's edits, except over words being typed here
  useEffect(() => {
    if (!base.current) setTitle(task.title);
  }, [task.title]);

  const leads = view.actions.includes("can_edit_any_task");
  const mayEdit =
    leads ||
    (view.actions.includes("can_edit_own_task") &&
      (task.owner_id === me || task.contributor_ids.includes(me)));
  const mayDelete =
    view.actions.includes("can_trash_any_task") ||
    (view.actions.includes("can_trash_own_task") && task.created_by === me);
  const names: Names = {
    code: view.code,
    statuses: view.statuses,
    labels: view.labels,
    tasks,
    nameOf,
  };

  /** True once saved. */
  async function save(from: Task, change: TaskChange): Promise<boolean> {
    setProblem(null);
    setClash(null);
    try {
      await changeTask(org, from, change);
      return true;
    } catch (e) {
      if (e instanceof Clash) setClash({ from, current: e.current as Task, change });
      else setProblem(e instanceof ApiError ? e.message : "Not saved: the server did not answer");
      return false;
    }
  }

  function commitTitle() {
    const from = base.current;
    base.current = null;
    const wanted = title.trim();
    if (!from || !wanted || wanted === from.title) return setTitle(task.title);
    void save(from, { title: wanted });
  }

  const status = view.statuses.find((s) => s.id === task.status_id);
  const parent = tasks.find((t) => t.id === task.parent_id);
  return (
    <aside
      className="panel"
      aria-labelledby="panel-title"
      onKeyDown={(e) => {
        // In the editor, Escape would throw away the place someone is writing in
        const writing = (e.target as HTMLElement).closest(".editor");
        // A dialog opened from here is elsewhere on the page, and closes only itself
        const inside = e.currentTarget.contains(e.target as Node);
        if (e.key === "Escape" && inside && !writing) onClose();
      }}
    >
      <header className="panel-head">
        <h2 id="panel-title" ref={heading} tabIndex={-1} className="code">
          {view.code}-{task.number}
          <span className="visually-hidden">: {task.title}</span>
        </h2>
        <Button kind="quiet" onPress={onClose}>
          Close
        </Button>
      </header>
      {parent && (
        <p className="panel-parent">
          Part of{" "}
          <Button kind="quiet" onPress={() => onOpen(parent.id)}>
            <span className="code">
              {view.code}-{parent.number}
            </span>{" "}
            {parent.title}
          </Button>
        </p>
      )}

      {clash && (
        <Notice tone="problem">
          <p>
            <strong>Someone changed this first.</strong>
          </p>
          <Difference {...clash} names={names} />
          <div className="row">
            <Button
              onPress={async () => {
                const { current, change } = clash;
                if (await save(current, change)) drafts.delete(task.id);
              }}
            >
              Use mine
            </Button>
            <Button
              kind="quiet"
              onPress={() => {
                setTitle(clash.current.title);
                if ("description" in clash.change) drafts.delete(task.id);
                setClash(null);
              }}
            >
              Keep theirs
            </Button>
          </div>
        </Notice>
      )}
      <Problem>{problem}</Problem>
      {!mayEdit && (
        <Notice>
          <p>You can read this task but not change it.</p>
        </Notice>
      )}

      <Field
        label="Title"
        value={title}
        onChange={(v) => {
          base.current ??= task;
          setTitle(v);
        }}
        onCommit={commitTitle}
        maxLength={500}
        isDisabled={!mayEdit}
      />
      <Leaves
        label="Task"
        leaves={[
          {
            id: "details",
            text: "Details",
            content: (
              <>
                <Description
                  // A choice between versions ends the editing
                  key={String(clash === null)}
                  org={org}
                  task={task}
                  mayEdit={mayEdit}
                  onSave={save}
                />
                {((levels.get(task.id) ?? 1) < MAX_LEVELS || task.children > 0) && (
                  <Subtasks org={org} view={view} task={task} tasks={tasks} onOpen={onOpen} />
                )}
                <div className="pair">
                  <Pick
                    label="Status"
                    value={task.status_id}
                    choices={view.statuses.map((s) => ({
                      id: s.id,
                      text: s.name,
                      content: <StatusMark category={s.category} name={s.name} />,
                    }))}
                    onChange={(status_id) =>
                      status?.id !== status_id && void save(task, { status_id })
                    }
                    isDisabled={!mayEdit}
                  />
                  <Pick
                    label="Priority"
                    value={String(task.priority) as "0"}
                    choices={PRIORITIES}
                    onChange={(p) =>
                      Number(p) !== task.priority && void save(task, { priority: Number(p) })
                    }
                    isDisabled={!mayEdit}
                  />
                </div>
                <Owner {...{ task, people, me, nameOf }} isDisabled={!leads} save={save} />
                <PickSome
                  label="Contributors"
                  none="Nobody"
                  value={task.contributor_ids}
                  choices={withFormer(
                    people.filter((p) => p.user_id !== task.owner_id),
                    task.contributor_ids,
                    nameOf,
                  )}
                  onChange={(contributor_ids) => void save(task, { contributor_ids })}
                  isDisabled={!leads}
                />
                <div className="pair">
                  <DateInput
                    label="Start"
                    value={task.start_on}
                    onChange={(start_on) => void save(task, { start_on })}
                    isDisabled={!leads}
                  />
                  <DateInput
                    label="Due"
                    value={task.due_on}
                    onChange={(due_on) => void save(task, { due_on })}
                    isDisabled={!leads}
                  />
                </div>
                <Estimate task={task} isDisabled={!mayEdit} save={save} />
                {(view.labels.length > 0 || leads) && (
                  <PickSome
                    label="Labels"
                    none={view.labels.length > 0 ? "None" : "Add labels under Setup first"}
                    value={task.label_ids}
                    choices={view.labels.map((l) => ({ id: l.id, text: l.name }))}
                    onChange={(label_ids) => void save(task, { label_ids })}
                    isDisabled={!mayEdit || view.labels.length === 0}
                  />
                )}
                {mayEdit && <PartOf {...{ view, task, tasks, levels }} save={save} />}
                <p className="panel-note">
                  Created by {task.created_by === me ? "you" : nameOf(task.created_by)}.
                </p>
                {mayDelete && (
                  <div className="row">
                    <Button onPress={() => setDeleting(true)}>Delete task</Button>
                  </div>
                )}
              </>
            ),
          },
          {
            id: "history",
            text: "History",
            content: <TaskHistory org={org} task={task} names={names} />,
          },
        ]}
      />
      <Sure
        title={`Delete ${view.code}-${task.number}?`}
        button="Delete"
        isOpen={deleting}
        onClose={() => setDeleting(false)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/tasks/{task_id}", {
            params: { path: { org_id: org, task_id: task.id } },
          });
          drafts.delete(task.id);
          onClose();
          dropTask(org, view.id, task.id);
        }}
      >
        <p>
          {tasks.some((t) => t.parent_id === task.id) && "Its subtasks go with it. "}
          You can restore it from the project’s trash for 30 days.
        </p>
      </Sure>
    </aside>
  );
}

type Save = (from: Task, change: TaskChange) => Promise<boolean>;

/** Someone may still have a task after leaving the project. */
function withFormer(people: Person[], ids: string[], nameOf: Props["nameOf"]): Choice<string>[] {
  const on = people.map((p) => ({ id: p.user_id, text: nameOf(p.user_id) }));
  const former = ids.filter((id) => !on.some((o) => o.id === id));
  return [...on, ...former.map((id) => ({ id, text: nameOf(id) }))];
}

/** Both versions of each field that two people changed. */
function Difference(props: { from: Task; current: Task; change: TaskChange; names: Names }) {
  const { from, current, change, names } = props;
  const theirs = current as unknown as Record<string, unknown>;
  const before = from as unknown as Record<string, unknown>;
  const differs = (a: unknown, b: unknown) => JSON.stringify(a) !== JSON.stringify(b);
  return Object.entries(change)
    .filter(([f, mine]) => differs(theirs[f], before[f]) && differs(theirs[f], mine))
    .map(([f, mine]) => (
      <dl key={f} className="versions">
        <dt>{FIELDS[f]} now</dt>
        <dd>{inWords(f, theirs[f], names)}</dd>
        <dt>Yours</dt>
        <dd>{inWords(f, mine, names)}</dd>
      </dl>
    ));
}

interface OwnerProps extends Pick_<Props, "task" | "people" | "me" | "nameOf"> {
  isDisabled: boolean;
  save: Save;
}

function Owner({ task, people, nameOf, isDisabled, save }: OwnerProps) {
  return (
    <Pick
      label="Owner"
      value={task.owner_id ?? NOBODY}
      choices={[
        { id: NOBODY, text: "No owner" },
        ...withFormer(people, task.owner_id ? [task.owner_id] : [], nameOf),
      ]}
      onChange={(id) => {
        const owner_id = id === NOBODY ? null : id;
        if (owner_id !== task.owner_id) void save(task, { owner_id });
      }}
      isDisabled={isDisabled}
    />
  );
}

function Estimate({ task, isDisabled, save }: { task: Task; isDisabled: boolean; save: Save }) {
  const now = task.estimate_secs === null ? "" : sayDuration(task.estimate_secs);
  const [typed, setTyped] = useState(now);
  const base = useRef<Task | null>(null);
  useEffect(() => {
    if (!base.current) setTyped(now);
  }, [now]);
  const wanted = readDuration(typed);
  return (
    <Field
      label="Estimate"
      hint="Like 2h 30m or 1.5"
      value={typed}
      onChange={(v) => {
        base.current ??= task;
        setTyped(v);
      }}
      onCommit={() => {
        const from = base.current;
        // Something unreadable stays, with the reason beside it
        if (!from || wanted === undefined) return;
        base.current = null;
        setTyped(wanted === null ? "" : sayDuration(wanted));
        if (wanted !== from.estimate_secs) void save(from, { estimate_secs: wanted });
      }}
      error={wanted === undefined ? "Write hours and minutes, like 2h 30m" : null}
      maxLength={20}
      isDisabled={isDisabled}
    />
  );
}

interface PartOfProps extends Pick_<Props, "view" | "task" | "tasks" | "levels"> {
  save: Save;
}

function PartOf({ view, task, tasks, levels, save }: PartOfProps) {
  const choices = useMemo(() => {
    // How many levels the task and its subtasks take up
    const height = (id: string): number =>
      1 + Math.max(0, ...tasks.filter((t) => t.parent_id === id).map((t) => height(t.id)));
    const tall = height(task.id);
    const inside = (t: Task | undefined): boolean =>
      t !== undefined && (t.id === task.id || inside(tasks.find((x) => x.id === t.parent_id)));
    return tasks
      .filter((t) => (levels.get(t.id) ?? 1) + tall <= MAX_LEVELS && !inside(t))
      .map((t) => ({ id: t.id, text: `${view.code}-${t.number} ${t.title}` }));
  }, [tasks, task.id, levels, view.code]);
  if (choices.length === 0) return null;
  return (
    <Find
      label="Part of"
      hint="Empty when it stands on its own"
      value={task.parent_id}
      choices={choices}
      onChange={(parent_id) => parent_id !== task.parent_id && void save(task, { parent_id })}
    />
  );
}

// --- description --------------------------------------------------------------

/** Words not saved yet. Kept while other tasks are looked at, until saved or discarded. */
const drafts = new Map<string, { from: TaskDetail; doc: RichTextDoc | null }>();

interface DescriptionProps {
  org: string;
  task: Task;
  mayEdit: boolean;
  onSave: Save;
}

function Description({ org, task, mayEdit, onSave }: DescriptionProps) {
  const { data: detail, isError } = useQuery(taskQuery(org, task.id));
  const [editing, setEditing] = useState(drafts.has(task.id));
  const [busy, setBusy] = useState(false);
  const draft = drafts.get(task.id);
  const label = <h3 className="panel-label">Description</h3>;
  if (isError && !detail) return <p role="alert">The description could not be loaded.</p>;
  if (!detail) return label;
  const stop = () => {
    drafts.delete(task.id);
    setEditing(false);
  };
  if (editing && draft && mayEdit) {
    return (
      <section className="panel-part" aria-label="Description">
        {label}
        <Suspense fallback={<p role="status">Opening the editor</p>}>
          <Editor
            label="Description"
            start={draft.doc}
            onChange={(doc) => {
              draft.doc = doc;
            }}
          />
        </Suspense>
        <div className="row">
          <Button
            kind="primary"
            isDisabled={busy}
            onPress={async () => {
              setBusy(true);
              const saved = await onSave(draft.from, { description: draft.doc });
              setBusy(false);
              if (saved) stop();
            }}
          >
            Save description
          </Button>
          <Button kind="quiet" onPress={stop}>
            Discard
          </Button>
        </div>
      </section>
    );
  }
  return (
    <section className="panel-part" aria-label="Description">
      <div className="panel-head">
        {label}
        {mayEdit && (
          <Button
            kind="quiet"
            onPress={() => {
              drafts.set(task.id, { from: detail, doc: detail.description });
              setEditing(true);
            }}
          >
            {detail.description ? "Edit description" : "Add description"}
          </Button>
        )}
      </div>
      {detail.description ? (
        <RichText doc={detail.description} />
      ) : (
        !mayEdit && <p className="quiet">None</p>
      )}
    </section>
  );
}

// --- subtasks -----------------------------------------------------------------

type SubtaskProps = Pick_<Props, "org" | "view" | "task" | "tasks" | "onOpen">;

function Subtasks({ org, view, task, tasks, onOpen }: SubtaskProps) {
  const [title, setTitle] = useState("");
  const attempt = useRef({ title: "", key: "" });
  const { busy, problem, run } = useAction();
  const children = tasks.filter((t) => t.parent_id === task.id);
  const mayAdd = view.actions.includes("can_create_task");
  if (children.length === 0 && !mayAdd) return null;
  const add = (e: FormEvent) => {
    e.preventDefault();
    const wanted = title.trim();
    if (!wanted || busy) return;
    if (attempt.current.title !== wanted) attempt.current = { title: wanted, key: newKey() };
    void run(async () => {
      await createTask(org, view.id, wanted, attempt.current.key, task.id);
      attempt.current = { title: "", key: "" };
      setTitle("");
    });
  };
  return (
    <section className="panel-part" aria-label="Subtasks">
      <div className="panel-head">
        <h3 className="panel-label">Subtasks</h3>
        {task.children > 0 && (
          <p className="quiet">
            {task.children_done} of {task.children} done
          </p>
        )}
      </div>
      {children.length > 0 && (
        <ul className="subtasks">
          {children.map((c) => {
            const status = view.statuses.find((s) => s.id === c.status_id);
            return (
              <li key={c.id}>
                <Button kind="quiet" onPress={() => onOpen(c.id)}>
                  {c.title}
                </Button>
                {status && <StatusMark category={status.category} name={status.name} />}
              </li>
            );
          })}
        </ul>
      )}
      {mayAdd && (
        <form className="new-subtask" onSubmit={add}>
          <Input
            aria-label="New subtask title"
            placeholder="Add a subtask"
            value={title}
            maxLength={500}
            onChange={(e) => setTitle(e.target.value)}
          />
          <Button type="submit" isDisabled={busy || !title.trim()}>
            Add
          </Button>
        </form>
      )}
      <Problem>{problem}</Problem>
    </section>
  );
}
