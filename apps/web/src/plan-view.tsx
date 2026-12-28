/** The Gantt with everything around it: how the plan stands, trying out other dates, and saving
 * them together with whatever they push. */
import {
  ApiError,
  data,
  newKey,
  type ProjectPlan,
  type ProjectView,
  type Shift,
  type Task,
} from "@stratum/api-client";
import { Button, DateInput, Dialog, Notice } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { useAction, words } from "./action.ts";
import { api, reloadTasks } from "./data.ts";
import { TaskGantt } from "./gantt.tsx";
import type { Group } from "./look.ts";
import { Problem } from "./parts.tsx";
import { afterOf, type Move, planQuery, previewQuery, startProject } from "./plan.ts";
import { onDay } from "./projects.tsx";
import { type Dates, lastDay, sameLength, sayLate, saySpan, worksOn } from "./timeline.ts";

interface Props {
  org: string;
  view: ProjectView;
  groups: Group[];
  /** All of the project, also what a filter hides. */
  tasks: Task[];
  onOpen: (task: string) => void;
  empty: ReactNode;
}
type Wish = Omit<Move, "version" | "task_id">;

const count = (n: number) => (n === 1 ? "1 task" : `${n} tasks`);

export function PlanView({ org, view, groups, tasks, onOpen, empty }: Props) {
  const client = useQueryClient();
  const plan = useQuery(planQuery(org, view.id));
  // None means that nothing is tried. An empty one asks only for what the dependencies need
  const [wishes, setWishes] = useState<Map<string, Wish> | null>(null);
  const [asking, setAsking] = useState<Task | null>(null);
  const [saved, setSaved] = useState<{ id: string | null; tasks: number } | null>(null);
  const [again, setAgain] = useState(false);
  const key = useRef({ token: "", key: "" });
  const { busy, problem, run } = useAction();
  const known = useMemo(() => new Map(tasks.map((t) => [t.id, t])), [tasks]);
  const moves = useMemo(
    () =>
      [...(wishes ?? [])].flatMap(([task_id, wish]): Move[] => {
        const task = known.get(task_id);
        return task ? [{ task_id, version: task.version, ...wish }] : [];
      }),
    [wishes, known],
  );
  const asked = previewQuery(org, view.id, moves, plan.dataUpdatedAt);
  const preview = useQuery({ ...asked, enabled: wishes !== null });
  const may = view.actions.includes("can_edit_any_task");

  const tried = useMemo(() => {
    if (!wishes) return new Map<string, Dates>();
    if (preview.data) return afterOf(preview.data.shifts);
    return new Map<string, Dates>(moves.map((m) => [m.task_id, m]));
  }, [wishes, moves, preview.data]);
  const baseline = useMemo(
    () => new Map(plan.data?.baseline?.items.map((i) => [i.task_id, i])),
    [plan.data],
  );
  const slack = useMemo(() => new Map(Object.entries(plan.data?.slack ?? {})), [plan.data]);
  const works = useMemo(() => (plan.data ? worksOn(plan.data.working) : () => true), [plan.data]);
  const stop = () => {
    setWishes(null);
    setAgain(false);
  };
  const wish = (task: Task, dates: Wish) => {
    setSaved(null);
    setAgain(false);
    setWishes((now) => new Map(now).set(task.id, dates));
  };

  const place = (task: Task, dates: Dates) => {
    const before = wishes?.get(task.id);
    if (!before || before.keep_days) return wish(task, { ...dates, keep_days: true });
    // Its length was changed a moment ago. Only this screen knows the new one
    const was = tried.get(task.id) ?? before;
    const due =
      dates.start_on && was.start_on && was.due_on
        ? sameLength(dates.start_on, { start_on: was.start_on, due_on: was.due_on }, works)
        : dates.due_on;
    wish(task, { start_on: dates.start_on, due_on: due, keep_days: false });
  };

  if (plan.isError && !plan.data)
    return (
      <Notice tone="problem">
        <p>{words(plan.error)}</p>
      </Notice>
    );
  if (!plan.data) return <p role="status">Working out the plan</p>;
  const path = { org_id: org, project_id: view.id };

  const save = () =>
    run(async () => {
      if (!preview.data) return;
      const { token } = preview.data;
      if (key.current.token !== token) key.current = { token, key: newKey() };
      try {
        const outcome = await data(
          api.POST("/v1/orgs/{org_id}/projects/{project_id}/schedule", {
            params: { path, header: { "idempotency-key": key.current.key } },
            body: { moves, token },
          }),
        );
        await reloadTasks(org, view.id);
        setSaved(outcome);
        stop();
      } catch (e) {
        if (e instanceof ApiError && ["changed_since_preview", "task_changed"].includes(e.code)) {
          await reloadTasks(org, view.id);
          await client.invalidateQueries({ queryKey: ["preview", org, view.id] });
          setAgain(true);
          return;
        }
        throw e;
      }
    });
  const undo = (id: string) =>
    run(async () => {
      await api.POST("/v1/orgs/{org_id}/bulk-changes/{change_id}/undo", {
        params: { path: { org_id: org, change_id: id } },
      });
      await reloadTasks(org, view.id);
      setSaved(null);
    });

  return (
    <>
      <Standing {...{ org, view, may }} plan={plan.data} onFix={() => setWishes(new Map())} />
      {saved && !wishes && (
        <Notice>
          <div className="row" role="status">
            <p>{count(saved.tasks)} moved.</p>
            {saved.id && (
              <Button
                tip="Puts the old dates back, except where someone changed them since"
                isDisabled={busy}
                onPress={() => void undo(saved.id as string)}
              >
                Undo
              </Button>
            )}
            <Button kind="quiet" onPress={() => setSaved(null)}>
              Dismiss
            </Button>
          </div>
        </Notice>
      )}
      {!wishes && <Problem>{problem}</Problem>}
      <TaskGantt
        view={view}
        groups={groups}
        links={plan.data.dependencies}
        {...{ slack, baseline, works, tried, onOpen, empty }}
        mayMove={() => may}
        onMove={(task, dates, how) => {
          const { start_on, due_on } = dates;
          if (how === "ask") setAsking(task);
          else if (how === "place") place(task, { start_on, due_on });
          else wish(task, { start_on, due_on, keep_days: false });
        }}
      />
      {wishes && (
        <section className="try-bar" aria-label="New dates">
          {again && (
            <Notice tone="problem">
              <p>Someone changed the plan just now. Look again, then save.</p>
            </Notice>
          )}
          {preview.isError ? (
            <Problem>{words(preview.error)}</Problem>
          ) : preview.data ? (
            <Shifts
              shifts={preview.data.shifts}
              wished={wishes}
              code={view.code}
              known={known}
              ends={[preview.data.ends_on_before, preview.data.ends_on]}
            />
          ) : (
            <p role="status">Working out what else moves</p>
          )}
          <Problem>{problem}</Problem>
          <div className="row">
            <Button
              kind="primary"
              tip="Saves all these moves at once. You can undo them for 24 hours"
              isDisabled={busy || preview.isFetching || !preview.data?.shifts.length}
              onPress={() => void save()}
            >
              Save new dates
            </Button>
            <Button kind="quiet" onPress={stop}>
              Cancel
            </Button>
          </div>
        </section>
      )}
      <Dialog
        title={asking ? `Dates of ${view.code}-${asking.number}` : ""}
        isOpen={asking !== null}
        onClose={() => setAsking(null)}
      >
        {asking && (
          <Ask
            task={asking}
            now={tried.get(asking.id) ?? asking}
            onTry={(dates) => {
              wish(asking, { ...dates, keep_days: false });
              setAsking(null);
            }}
          />
        )}
      </Dialog>
    </>
  );
}

interface StandingProps {
  org: string;
  view: ProjectView;
  may: boolean;
  plan: ProjectPlan;
  onFix: () => void;
}

/** How the plan stands, in a few words. */
function Standing({ org, view, may, plan, onFix }: StandingProps) {
  const { busy, problem, run } = useAction();
  const { baseline, ends_on: ends, too_early: early } = plan;
  const planned = baseline && lastDay(baseline.items);
  const late = sayLate(planned, ends);
  const critical = Object.values(plan.slack).filter((days) => days === 0).length;
  const starts = view.status === "planned" && view.actions.includes("can_manage");
  return (
    <div className="standing">
      <p>
        {ends ? <>Ends {onDay(ends)}</> : "No open task has dates yet"}
        {late && <strong>, {late}</strong>}
        {baseline && !late && ends && ", as planned"}
        {critical > 0 && `. ${count(critical)} critical`}
      </p>
      {early.length > 0 && (
        <p>
          {count(early.length)} {early.length === 1 ? "lies" : "lie"} earlier than what{" "}
          {early.length === 1 ? "it waits" : "they wait"} for allows.{" "}
          {may && (
            <Button kind="quiet" tip="Only shows it. Nothing moves until you save" onPress={onFix}>
              Show where {early.length === 1 ? "it" : "they"} would go
            </Button>
          )}
        </p>
      )}
      {!baseline && may && ends && (
        <div className="row">
          <p className="quiet">
            {starts
              ? "Starting the project keeps these dates as its baseline, to compare with."
              : "No baseline yet, so nothing to compare with."}
          </p>
          <Button
            tip={
              starts
                ? "Also changes the project’s status to Active"
                : "Keeps the dates of now to compare with. There is one for each project, and it stays"
            }
            isDisabled={busy}
            onPress={() =>
              void run(async () => {
                if (starts) return startProject(org, view);
                await api.POST("/v1/orgs/{org_id}/projects/{project_id}/baselines", {
                  params: { path: { org_id: org, project_id: view.id } },
                });
                await reloadTasks(org, view.id);
              })
            }
          >
            {!starts && <Glyph name="baseline" size={16} />}
            {starts ? "Start project" : "Save baseline"}
          </Button>
        </div>
      )}
      <Problem>{problem}</Problem>
    </div>
  );
}

interface ShiftsProps {
  shifts: Shift[];
  wished: Map<string, unknown>;
  known: Map<string, Task>;
  code: string;
  ends: [before: string | null, after: string | null];
}

function Shifts({ shifts, wished, known, code, ends: [before, after] }: ShiftsProps) {
  const others = shifts.filter((s) => !wished.has(s.task_id));
  const list = [...shifts.filter((s) => wished.has(s.task_id)), ...others];
  return (
    <>
      <p role="status">
        <strong>
          {shifts.length === 0
            ? "Nothing moves."
            : others.length === 0
              ? "Nothing else moves."
              : `${others.length}${wished.size > 0 ? " more" : ""} ${others.length === 1 ? "task moves" : "tasks move"}.`}
        </strong>{" "}
        {before && after && before !== after
          ? `The project ends ${saySpan({ start_on: null, due_on: after })} instead of ${saySpan({ start_on: null, due_on: before })}.`
          : shifts.length > 0 && "The project ends on the same day."}
      </p>
      {list.length > 0 && (
        <details>
          <summary>Show {count(list.length)}</summary>
          <ul className="shifts">
            {list.slice(0, 200).map((s) => (
              <li key={s.task_id}>
                <span className="code">
                  {code}-{known.get(s.task_id)?.number}
                </span>{" "}
                {known.get(s.task_id)?.title}: <span className="was">{saySpan(s.before)}</span>{" "}
                <span aria-hidden="true">→</span>
                <span className="visually-hidden"> becomes </span> {saySpan(s.after)}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

/** Dates typed by hand, for the keyboard and for exact ones. */
function Ask({ task, now, onTry }: { task: Task; now: Dates; onTry: (dates: Dates) => void }) {
  const [start, setStart] = useState(now.start_on);
  const [due, setDue] = useState(now.due_on);
  // What is typed reaches the state only on leaving a field, which pressing the button does
  const latest = useRef({ start, due });
  useEffect(() => {
    latest.current = { start, due };
  }, [start, due]);
  const wrong = start !== null && due !== null && due < start;
  return (
    <div className="stack">
      <p>{task.title}</p>
      <div className="pair">
        {!task.milestone && <DateInput label="Start" value={start} onChange={setStart} />}
        <DateInput label={task.milestone ? "Date" : "Due"} value={due} onChange={setDue} />
      </div>
      <Problem>{wrong ? "The due date is before the start date" : null}</Problem>
      <Button
        kind="primary"
        tip="Shows it first. Nothing is saved yet"
        isDisabled={wrong}
        onPress={() =>
          onTry({
            start_on: task.milestone ? null : latest.current.start,
            due_on: latest.current.due,
          })
        }
      >
        See what else moves
      </Button>
    </div>
  );
}
