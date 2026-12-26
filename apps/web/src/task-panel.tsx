import {
  ApiError,
  type Person,
  type ProjectView,
  type Task,
  type TaskChange,
} from "@stratum/api-client";
import { Button, type Choice, DateInput, Field, Notice, Pick, StatusMark } from "@stratum/ui";
import { useEffect, useRef, useState } from "react";
import { Clash, changeTask } from "./data.ts";

const PRIORITIES: Choice<"0" | "1" | "2" | "3">[] = [
  { id: "0", text: "Critical" },
  { id: "1", text: "High" },
  { id: "2", text: "Normal" },
  { id: "3", text: "Low" },
];

const NOBODY = "nobody";

interface Props {
  org: string;
  view: ProjectView;
  task: Task;
  me: string;
  /** Who can be given the task. */
  people: Person[];
  nameOf: (id: string | null | undefined) => string;
  onClose: () => void;
}

export function TaskPanel({ org, view, task, me, people, nameOf, onClose }: Props) {
  const [title, setTitle] = useState(task.title);
  // The task as it was when typing began. Saving against a newer one would hide a conflict.
  const base = useRef<Task | null>(null);
  const [clash, setClash] = useState<{ current: Task; change: TaskChange } | null>(null);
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
  const mayEdit = leads || (view.actions.includes("can_edit_own_task") && task.owner_id === me);

  async function save(from: Task, change: TaskChange) {
    setProblem(null);
    setClash(null);
    try {
      await changeTask(org, from, change);
    } catch (e) {
      if (e instanceof Clash) setClash({ current: e.current as Task, change });
      else setProblem(e instanceof ApiError ? e.message : "Not saved: the server did not answer");
    }
  }

  function commitTitle() {
    const from = base.current;
    base.current = null;
    const wanted = title.trim();
    if (!from || wanted === from.title) return setTitle(task.title);
    if (!wanted) return setTitle(task.title);
    void save(from, { title: wanted });
  }

  const inline = (id: string) => (id === me ? "you" : nameOf(id));
  const owners = [
    { id: NOBODY, text: "No owner" },
    ...people.map((p) => ({ id: p.user_id, text: p.user_id === me ? "You" : p.name })),
  ];
  // Someone may still own a task after leaving the project
  if (task.owner_id && !owners.some((o) => o.id === task.owner_id)) {
    owners.push({ id: task.owner_id, text: nameOf(task.owner_id) });
  }
  const status = view.statuses.find((s) => s.id === task.status_id);
  return (
    <aside
      className="panel"
      aria-labelledby="panel-title"
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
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

      {clash && (
        <Notice tone="problem">
          <p>
            <strong>Someone changed this first.</strong>{" "}
            {clash.change.title
              ? `The title is now “${clash.current.title}”. Yours was “${clash.change.title}”.`
              : "Your change was not saved."}
          </p>
          <div className="row">
            <Button onPress={() => void save(clash.current, clash.change)}>Use mine</Button>
            <Button
              kind="quiet"
              onPress={() => {
                setTitle(clash.current.title);
                setClash(null);
              }}
            >
              Keep theirs
            </Button>
          </div>
        </Notice>
      )}
      {problem && (
        <Notice tone="problem">
          <p>{problem}</p>
        </Notice>
      )}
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
      <Pick
        label="Status"
        value={task.status_id}
        choices={view.statuses.map((s) => ({
          id: s.id,
          text: s.name,
          content: <StatusMark category={s.category} name={s.name} />,
        }))}
        onChange={(status_id) => status?.id !== status_id && void save(task, { status_id })}
        isDisabled={!mayEdit}
      />
      <Pick
        label="Priority"
        value={String(task.priority) as "0"}
        choices={PRIORITIES}
        onChange={(p) => Number(p) !== task.priority && void save(task, { priority: Number(p) })}
        isDisabled={!mayEdit}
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
      <Pick
        label="Owner"
        value={task.owner_id ?? NOBODY}
        choices={owners}
        onChange={(id) => {
          const owner_id = id === NOBODY ? null : id;
          if (owner_id !== task.owner_id) void save(task, { owner_id });
        }}
        isDisabled={!leads}
      />
      <p className="panel-note">Created by {inline(task.created_by)}.</p>
    </aside>
  );
}
