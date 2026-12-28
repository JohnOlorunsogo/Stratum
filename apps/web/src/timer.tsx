/** The timer in the rail: always in sight while it runs, on whichever page. */
import { data, newKey, type TimerView } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { readDuration, sayDuration } from "@stratum/shared/duration";
import { LONG, ranFor } from "@stratum/shared/weeks";
import { Button, Dialog, Field } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { useAction } from "./action.ts";
import { api, queries } from "./data.ts";
import { Problem, Sure } from "./parts.tsx";
import { reloadTime, timerQuery } from "./time.ts";

/** Starts one, which stops and saves the one that runs. */
export async function startTimer(
  org_id: string,
  what: { project_id: string; task_id?: string; note?: string | null; billable?: boolean },
  seconds?: number,
): Promise<void> {
  const state = await data(
    api.POST("/v1/orgs/{org_id}/timer", {
      params: { path: { org_id }, header: { "idempotency-key": newKey() } },
      body: { ...what, today: today(), ...(seconds ? { seconds } : {}) },
    }),
  );
  queries.setQueryData(timerQuery(org_id).queryKey, state.timer);
  await reloadTime(org_id);
}

/** Hours and minutes. Said to nobody aloud: it would talk without end. */
function Running({ since }: { since: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 5_000);
    return () => clearInterval(timer);
  }, []);
  const secs = ranFor(since, now);
  return (
    <>
      <span className="timer-time code">{sayDuration(Math.floor(secs / 60) * 60)}</span>
      {secs >= LONG && <span className="timer-long">Still working on this?</span>}
    </>
  );
}

export function RailTimer({ org }: { org: string }) {
  const { data: timer } = useQuery(timerQuery(org));
  const [ending, setEnding] = useState<"stop" | "discard" | null>(null);
  const { busy, problem, run } = useAction();
  if (!timer) return null;
  const elsewhere = timer.org_id !== org;
  const long = () => ranFor(timer.started_at, Date.now()) >= LONG;
  const stop = () =>
    run(async () => {
      await stopTimer(org);
    });
  return (
    <section className="timer" aria-label="Timer">
      <p className="timer-what">
        <span className="timer-dot" aria-hidden="true" />
        <Running since={timer.started_at} />
      </p>
      <p className="timer-on">
        {elsewhere ? "In another organization" : <Subject timer={timer} />}
      </p>
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          isDisabled={busy}
          tip="Saves what it counted, in whole minutes, on the day it was started"
          onPress={() => (long() ? setEnding("stop") : void stop())}
        >
          Stop timer
        </Button>
        <Button
          kind="quiet"
          tip="Ends the timer without saving any time. You are asked first"
          onPress={() => setEnding("discard")}
        >
          Discard
        </Button>
      </div>
      <Dialog
        title="How long was it really?"
        isOpen={ending === "stop"}
        onClose={() => setEnding(null)}
      >
        <HowLong
          button="Stop timer"
          onSay={(seconds) => stopTimer(org, seconds)}
          onDone={() => setEnding(null)}
        />
      </Dialog>
      <Sure
        title="Discard this timer?"
        button="Discard timer"
        isOpen={ending === "discard"}
        onClose={() => setEnding(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/timer", { params: { path: { org_id: org } } });
          await reloadTime(org);
        }}
      >
        <p>The time it counted is not saved.</p>
      </Sure>
    </section>
  );
}

function Subject({ timer }: { timer: TimerView }) {
  const { project, task } = timer;
  if (!project) return "A project you have left";
  return (
    <Link
      to="/o/$org/p/$project"
      params={{ org: timer.org_id, project: project.id }}
      search={task ? { task: task.id } : {}}
    >
      <span className="code">{task ? `${project.code}-${task.number}` : project.code}</span>{" "}
      {task?.title ?? project.name}
    </Link>
  );
}

async function stopTimer(org_id: string, seconds?: number): Promise<void> {
  await api.POST("/v1/orgs/{org_id}/timer/stop", {
    params: { path: { org_id }, header: { "idempotency-key": newKey() } },
    body: seconds ? { seconds } : {},
  });
  queries.setQueryData(timerQuery(org_id).queryKey, null);
  await reloadTime(org_id);
}

interface HowLongProps {
  button: string;
  onSay: (seconds: number) => Promise<void>;
  onDone: () => void;
}

/** After more than 10 hours a timer was most likely forgotten. */
export function HowLong({ button, onSay, onDone }: HowLongProps) {
  const [typed, setTyped] = useState("");
  const { busy, problem, run } = useAction();
  const seconds = readDuration(typed);
  const fits = typeof seconds === "number" && seconds >= 60 && seconds <= 86_400;
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (fits) void run(() => onSay(seconds)).then((ok) => ok && onDone());
      }}
    >
      <p>The timer has run for more than 10 hours. Say how long you worked, and that is saved.</p>
      <Field
        label="Time worked"
        hint="Like 7h 30m or 7.5"
        value={typed}
        onChange={setTyped}
        error={typed && !fits ? "Write between 1 minute and 24 hours, like 7h 30m" : null}
        maxLength={20}
        autoFocus
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !fits}>
          {button}
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
