/** In a task: whether it comes again, and how often. */
import { data, type ProjectView, type Repeat, type Task } from "@stratum/api-client";
import { Button, Check, type Choice, DateInput, Field, Pick } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useAction } from "./action.ts";
import { api, queries, saveTask, taskQuery } from "./data.ts";
import { Problem } from "./parts.tsx";
import { planQuery, reloadPlan } from "./plan.ts";
import { onDay } from "./projects.tsx";
import { sayRule, WEEKDAYS, weekdayOf } from "./repeat-words.ts";

const UNITS = [
  { id: "day", text: "Working days" },
  { id: "week", text: "Weeks" },
  { id: "month", text: "Months" },
] satisfies Choice<Repeat["unit"]>[];

interface Props {
  org: string;
  view: ProjectView;
  task: Task;
  may: boolean;
}

export function Repeating({ org, view, task, may }: Props) {
  const { data: plan } = useQuery(planQuery(org, view.id));
  const { busy, problem, run } = useAction();
  const [changing, setChanging] = useState(false);
  if (!plan) return null;
  const rule = task.repeat_id ? plan.repeats.find((r) => r.id === task.repeat_id) : undefined;
  if (!rule && !may) return null;
  const path = { org_id: org, task_id: task.id };
  const reload = async () => {
    const now = await queries.fetchQuery({ ...taskQuery(org, task.id), staleTime: 0 });
    saveTask(org, now);
    await reloadPlan(org, view.id);
  };
  const from = task.start_on ?? task.due_on;
  return (
    <section className="panel-part" aria-label="Repeats">
      <div className="panel-head">
        <h3 className="panel-label">Repeats</h3>
        {may && !changing && (rule || from) && (
          <Button
            kind="quiet"
            tip="Each new one is a copy of the newest, made the day before it begins"
            onPress={() => setChanging(true)}
          >
            {rule ? "Change how it repeats" : "Repeat this task"}
          </Button>
        )}
      </div>
      {rule && !changing && (
        <p>
          {sayRule(rule)}.{" "}
          <span className="quiet">
            {rule.next_on ? (
              <>Next: {onDay(rule.next_on)}, made the day before from the newest one.</>
            ) : (
              "That was the last one."
            )}
          </span>
        </p>
      )}
      {!rule && !from && <p className="quiet">Give it a date first. It repeats from there.</p>}
      {changing && (
        <How
          rule={rule}
          from={from}
          onSave={async (body) => {
            await data(
              api.PUT("/v1/orgs/{org_id}/tasks/{task_id}/repeat", { params: { path }, body }),
            );
            await reload();
            setChanging(false);
          }}
          onClose={() => setChanging(false)}
        >
          {rule && (
            <Button
              kind="quiet"
              tip="No more are made. Those that are there stay"
              isDisabled={busy}
              onPress={() =>
                void run(async () => {
                  await api.DELETE("/v1/orgs/{org_id}/tasks/{task_id}/repeat", {
                    params: { path },
                  });
                  await reload();
                  setChanging(false);
                })
              }
            >
              Stop repeating
            </Button>
          )}
        </How>
      )}
      <Problem>{problem}</Problem>
    </section>
  );
}

type New = Omit<Repeat, "id" | "next_on">;
interface HowProps {
  rule: Repeat | undefined;
  from: string | null;
  onSave: (rule: New) => Promise<void>;
  onClose: () => void;
  children: React.ReactNode;
}

function How({ rule, from, onSave, onClose, children }: HowProps) {
  const [unit, setUnit] = useState<Repeat["unit"]>(rule?.unit ?? "week");
  const [typed, setTyped] = useState(String(rule?.every ?? 1));
  const [weekdays, setWeekdays] = useState(
    rule?.weekdays.length ? rule.weekdays : [from ? weekdayOf(from) : 0],
  );
  const [until, setUntil] = useState(rule?.until ?? null);
  const { busy, problem, run } = useAction();
  const every = /^[1-9]\d?$/.test(typed.trim()) ? Number(typed) : null;
  const fits = every !== null && (unit !== "week" || weekdays.length > 0);
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (fits)
      void run(() => onSave({ unit, every, weekdays: unit === "week" ? weekdays : [], until }));
  };
  return (
    <form className="stack" onSubmit={save}>
      <div className="pair">
        <Field label="Every" value={typed} onChange={setTyped} maxLength={2} autoFocus />
        <Pick label="Counted in" value={unit} choices={UNITS} onChange={setUnit} />
      </div>
      {unit === "week" && (
        <fieldset className="checks">
          <legend>On</legend>
          {WEEKDAYS.map((d, i) => (
            <Check
              key={d}
              isSelected={weekdays.includes(i)}
              onChange={(on) =>
                setWeekdays((now) => (on ? [...now, i].sort() : now.filter((x) => x !== i)))
              }
            >
              {d}
            </Check>
          ))}
        </fieldset>
      )}
      {unit === "month" && (
        <p className="quiet">
          On the same day of the month. If that is a day off, on the next working day.
        </p>
      )}
      <DateInput
        label="Last day, if there is one"
        help="None is made for a day after this. Left empty, it goes on"
        value={until}
        onChange={setUntil}
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" isDisabled={busy || !fits}>
          Save
        </Button>
        <Button kind="quiet" onPress={onClose}>
          Cancel
        </Button>
        {children}
      </div>
    </form>
  );
}
