import { ApiError, type ProjectView, type Task, type TaskChange } from "@stratum/api-client";
import { day, today } from "@stratum/shared/day";
import { Clash } from "@stratum/shared/merge";
import { Button, Notice, Revision, StatusMark } from "@stratum/ui";
import { Board } from "@stratum/ui/board";
import { useCallback, useContext, useMemo, useRef, useState } from "react";
import { moveTask } from "./data.ts";
import { mayChange } from "./may.ts";
import { Problem } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { Difference } from "./task-panel.tsx";
import { BesideRows } from "./task-table.tsx";
import { PRIORITY } from "./task-words.tsx";

interface Props {
  view: ProjectView;
  org: string;
  /** In their own order. */
  tasks: Task[];
  me: string;
  nameOf: (id: string | null | undefined) => string;
  realNameOf: (id: string | null | undefined) => string;
  onOpen: (task: string) => void;
}

export function TaskBoard({ view, org, tasks, me, nameOf, realNameOf, onOpen }: Props) {
  const [clash, setClash] = useState<{ from: Task; current: Task; change: TaskChange } | null>(
    null,
  );
  const [problem, setProblem] = useState<string | null>(null);
  const columns = useMemo(() => {
    const by = Map.groupBy(tasks, (t) => t.status_id);
    return view.statuses.map((s) => ({
      id: s.id,
      name: s.name,
      head: <StatusMark category={s.category} name={s.name} />,
      cards: by.get(s.id) ?? [],
    }));
  }, [tasks, view.statuses]);

  // Read when a card is moved, so a new list of tasks does not draw every card again
  const now = useRef({ tasks, onOpen });
  now.current = { tasks, onOpen };

  const move = useCallback(
    async (from: Task, status_id: string, place: TaskChange["place"]) => {
      setClash(null);
      setProblem(null);
      try {
        await moveTask(org, from, status_id, place);
      } catch (e) {
        if (e instanceof Clash)
          setClash({ from, current: e.current as Task, change: { status_id } });
        else
          setProblem(
            e instanceof ApiError ? e.message : "The card went back: the server did not answer",
          );
      }
    },
    [org],
  );
  const onMove = useCallback(
    (id: string, column: string, beside: { side: "before" | "after"; id: string } | null) => {
      const task = now.current.tasks.find((t) => t.id === id);
      if (task) void move(task, column, beside && { side: beside.side, task_id: beside.id });
    },
    [move],
  );
  const open = useCallback((id: string) => now.current.onOpen(id), []);
  const mayMove = useCallback((t: Task) => mayChange(view, t, me), [view, me]);
  const called = useCallback((t: Task) => `${view.code}-${t.number} ${t.title}`, [view.code]);
  const card = useCallback(
    (t: Task) => <Card task={t} view={view} nameOf={nameOf} realNameOf={realNameOf} />,
    [view, nameOf, realNameOf],
  );
  return (
    <>
      {clash && (
        <Notice tone="problem">
          <p>
            <strong>
              Someone moved {view.code}-{clash.from.number} first.
            </strong>
          </p>
          <Difference
            {...clash}
            names={{
              code: view.code,
              statuses: view.statuses,
              labels: view.labels,
              fields: view.fields,
              tasks,
              nameOf,
            }}
          />
          <div className="row">
            <Button
              tip="Moves the card to the column you chose after all"
              onPress={() => void move(clash.current, clash.change.status_id as string, undefined)}
            >
              Use mine
            </Button>
            <Button
              kind="quiet"
              tip="Leaves the card in the column they chose"
              onPress={() => setClash(null)}
            >
              Keep theirs
            </Button>
          </div>
        </Notice>
      )}
      <Problem>{problem}</Problem>
      <Board
        label="Board"
        columns={columns}
        nameOf={called}
        mayMove={mayMove}
        onMove={onMove}
        onOpen={open}
      >
        {card}
      </Board>
    </>
  );
}

function Card({
  task,
  view,
  nameOf,
  realNameOf,
}: { task: Task } & Pick<Props, "view" | "nameOf" | "realNameOf">) {
  const { changedBy } = useContext(BesideRows);
  const by = changedBy(task.id);
  const category = view.statuses.find((s) => s.id === task.status_id)?.category;
  const closed = category === "done" || category === "cancelled";
  const late = !closed && task.due_on !== null && task.due_on < today();
  const labels = view.labels.filter((l) => task.label_ids.includes(l.id));
  const owner = task.owner_id ? nameOf(task.owner_id) : null;
  const faceName = task.owner_id ? realNameOf(task.owner_id) : null;
  return (
    <div className="card-face" data-closed={closed || undefined}>
      <p className="card-top">
        <span className="code">
          {view.code}-{task.number}
        </span>
        {by && <Revision by={by} />}
      </p>
      <p className="title">{task.title}</p>
      {(task.priority < 2 || labels.length > 0) && (
        <p className="card-tags">
          {task.priority < 2 && <span className="tag">{PRIORITY[task.priority]}</span>}
          {labels.map((l) => (
            <span key={l.id} className="tag">
              {l.name}
            </span>
          ))}
        </p>
      )}
      <p className="card-foot">
        <span className="card-owner">
          {owner ? (
            <>
              <PersonFace id={task.owner_id} name={faceName ?? owner} size={24} />
              <span>{owner}</span>
            </>
          ) : (
            <span className="card-unowned">No owner</span>
          )}
        </span>
        {task.children > 0 && (
          <span>
            {task.children_done} of {task.children} done
          </span>
        )}
        {task.due_on && (
          <span className="card-due" data-late={late || undefined}>
            {day.format(new Date(task.due_on))}
            {late && " · late"}
          </span>
        )}
      </p>
    </div>
  );
}
