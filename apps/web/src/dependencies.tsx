/** In a task: what it waits for, and what waits for it. */
import { type Dependency, data, type ProjectView, type Task } from "@stratum/api-client";
import { Button, Field, Find, Pick } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useAction } from "./action.ts";
import { api } from "./data.ts";
import { HOW, sayLink } from "./dependency-words.ts";
import { Problem } from "./parts.tsx";
import { planQuery, reloadPlan } from "./plan.ts";
import { sayLate, saySpan } from "./timeline.ts";

type Kind = Dependency["kind"];
const KINDS = (Object.keys(HOW) as Kind[]).map((id) => ({
  id,
  text: `This one ${HOW[id]}`,
}));
interface Props {
  org: string;
  view: ProjectView;
  task: Task;
  tasks: Task[];
  may: boolean;
  onOpen: (task: string) => void;
}

export function Dependencies({ org, view, task, tasks, may, onOpen }: Props) {
  const { data: plan } = useQuery(planQuery(org, view.id));
  const { busy, problem, run } = useAction();
  const [adding, setAdding] = useState(false);
  if (!plan) return null;
  const waits = plan.dependencies.filter((d) => d.after_id === task.id);
  const holds = plan.dependencies.filter((d) => d.before_id === task.id);
  const planned = plan.baseline?.items.find((i) => i.task_id === task.id);
  const reload = () => reloadPlan(org, view.id);
  const drop = (d: Dependency) =>
    run(async () => {
      await api.DELETE("/v1/orgs/{org_id}/tasks/{task_id}/dependencies/{before_id}", {
        params: { path: { org_id: org, task_id: d.after_id, before_id: d.before_id } },
      });
      await reload();
    });
  const list = (label: string, links: Dependency[], other: "before_id" | "after_id") =>
    links.length > 0 && (
      <ul className="subtasks" aria-label={label}>
        {links.map((d) => {
          const t = tasks.find((x) => x.id === d[other]);
          return (
            t && (
              <li key={t.id}>
                <span>
                  <Button kind="quiet" onPress={() => onOpen(t.id)}>
                    {t.title}
                  </Button>
                  <span className="quiet dependency-how">
                    {sayLink(
                      other === "before_id" ? "waits_for" : "holds_back",
                      d.kind,
                      d.lag_days,
                    )}
                  </span>
                </span>
                {may && (
                  <Button
                    kind="quiet"
                    tip="Neither task moves. Both keep a note of it in their history"
                    aria-label={`Remove the dependency ${other === "before_id" ? "on" : "of"} ${t.title}`}
                    isDisabled={busy}
                    onPress={() => void drop(d)}
                  >
                    Remove
                  </Button>
                )}
              </li>
            )
          );
        })}
      </ul>
    );
  return (
    <>
      {planned && (
        <p className="panel-note">
          Baseline: {saySpan(planned)}
          {sayLate(planned.due_on, task.due_on) && `. Now ${sayLate(planned.due_on, task.due_on)}`}.
        </p>
      )}
      {(waits.length > 0 || may) && (
        <section className="panel-part" aria-label="Waits for">
          <div className="panel-head">
            <h3 className="panel-label">Waits for</h3>
            {may && !adding && (
              <Button
                kind="quiet"
                tip="Ties it to another task of this project. No date changes by itself"
                onPress={() => setAdding(true)}
              >
                Add what it waits for
              </Button>
            )}
          </div>
          {list("Waits for", waits, "before_id")}
          {adding && (
            <Add
              choices={tasks
                .filter((t) => t.id !== task.id && !waits.some((d) => d.before_id === t.id))
                .map((t) => ({ id: t.id, text: `${view.code}-${t.number} ${t.title}` }))}
              onAdd={async (before_id, kind, lag_days) => {
                await data(
                  api.PUT("/v1/orgs/{org_id}/tasks/{task_id}/dependencies/{before_id}", {
                    params: { path: { org_id: org, task_id: task.id, before_id } },
                    body: { kind, lag_days },
                  }),
                );
                await reload();
                setAdding(false);
              }}
              onClose={() => setAdding(false)}
            />
          )}
        </section>
      )}
      {holds.length > 0 && (
        <section className="panel-part" aria-label="Holds back">
          <h3 className="panel-label">Holds back</h3>
          {list("Holds back", holds, "after_id")}
        </section>
      )}
      <Problem>{problem}</Problem>
    </>
  );
}

interface AddProps {
  choices: { id: string; text: string }[];
  onAdd: (before: string, kind: Kind, lag: number) => Promise<void>;
  onClose: () => void;
}

function Add({ choices, onAdd, onClose }: AddProps) {
  const [before, setBefore] = useState<string | null>(null);
  const [kind, setKind] = useState<Kind>("FS");
  const [gap, setGap] = useState("0");
  const { busy, problem, run } = useAction();
  const days = /^[-−]?\d{1,3}$/.test(gap.trim()) ? Number(gap.trim().replace("−", "-")) : null;
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (before && days !== null) void run(() => onAdd(before, kind, days));
  };
  return (
    <form className="stack" onSubmit={add}>
      <Find label="Task to wait for" value={before} choices={choices} onChange={setBefore} />
      <Pick
        label="How"
        help="Which ends are tied. Usually a task starts after another one finishes"
        value={kind}
        choices={KINDS}
        onChange={setKind}
      />
      <Field
        label="Working days between"
        hint="Less than 0 to overlap, like -2"
        value={gap}
        onChange={setGap}
        maxLength={4}
        error={days === null ? "Write a whole number" : null}
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" isDisabled={busy || !before || days === null}>
          Add
        </Button>
        <Button kind="quiet" onPress={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
