/** Time somebody worked: writing it down, changing it, and putting right what was approved. */
import { data, type EntryView, ifMatch, newKey, type Task } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { readDuration, sayDuration } from "@stratum/shared/duration";
import { LONGEST_NOTE } from "@stratum/shared/limits";
import { Button, Check, DateInput, Dialog, Field, Find } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { api, everyProjectQuery, tasksQuery } from "./data.ts";
import { Problem, Sure } from "./parts.tsx";
import { reloadTime } from "./time.ts";
import { HowLong, startTimer } from "./timer.tsx";

/** Shorter or longer is a mistake, and the server says so too. */
const fits = (secs: number | null | undefined): secs is number =>
  typeof secs === "number" && secs >= 60 && secs <= 86_400;
const WANTS = "Write between 1 minute and 24 hours, like 1h 30m";

interface TimeFieldsProps {
  time: string;
  onTime: (typed: string) => void;
  billable: boolean;
  onBillable: (on: boolean) => void;
  note: string;
  onNote: (typed: string) => void;
}

function TimeFields(p: TimeFieldsProps) {
  return (
    <>
      <Field
        label="Time worked"
        hint="Like 1h 30m or 1.5"
        value={p.time}
        onChange={p.onTime}
        error={p.time && !fits(readDuration(p.time)) ? WANTS : null}
        maxLength={20}
      />
      <Field
        label="Note"
        help="Your approvers read it, and it goes into the detailed billing file"
        value={p.note}
        onChange={p.onNote}
        maxLength={LONGEST_NOTE}
      />
      <Check
        help="Untick it for time the client does not pay for. The hours still count"
        isSelected={p.billable}
        onChange={p.onBillable}
      >
        Billable to the client
      </Check>
    </>
  );
}

interface OnProps {
  org: string;
  project: string | null;
  task: string | null;
  onProject: (id: string | null) => void;
  onTask: (id: string | null) => void;
}

/** What it was for. */
function On({ org, project, task, onProject, onTask }: OnProps) {
  const { data: projects = [] } = useQuery(everyProjectQuery(org));
  const { data: tasks } = useQuery({
    ...tasksQuery(org, project ?? ""),
    enabled: project !== null,
  });
  const code = projects.find((p) => p.id === project)?.code;
  return (
    <>
      <Find
        // Its choices are read once, so it starts again when they are there
        key={`p${projects.length}`}
        label="Project"
        value={project}
        choices={projects.map((p) => ({ id: p.id, text: `${p.code} ${p.name}` }))}
        onChange={(id) => {
          onProject(id);
          onTask(null);
        }}
      />
      {project && (
        <Find
          key={`t${project}${tasks?.length}`}
          label="Task"
          hint="Leave empty for work on the project as a whole"
          value={task}
          choices={(tasks ?? []).map((t: Task) => ({
            id: t.id,
            text: `${code}-${t.number} ${t.title}`,
          }))}
          onChange={onTask}
        />
      )}
    </>
  );
}

interface LogProps {
  org: string;
  /** Already known, on a task. */
  on?: { project_id: string; task_id: string };
  day?: string;
  /** Said once it is saved. */
  onSaved?: (day: string) => void;
}

/** Writes down time, or starts the timer on the same thing. */
export function LogTime({ org, on, day, onSaved }: LogProps) {
  const [project, setProject] = useState<string | null>(on?.project_id ?? null);
  const [task, setTask] = useState<string | null>(on?.task_id ?? null);
  const [worked, setWorked] = useState<string | null>(day ?? today());
  const [time, setTime] = useState("");
  const [note, setNote] = useState("");
  const [billable, setBillable] = useState(true);
  const [long, setLong] = useState(false);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const seconds = readDuration(time);
  const about = {
    project_id: project ?? "",
    ...(task ? { task_id: task } : {}),
    billable,
    note: note.trim() || null,
  };
  const clear = () => {
    attempt.current = { what: "", key: "" };
    setTime("");
    setNote("");
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!project || !worked || !fits(seconds)) return;
    const body = { ...about, worked_on: worked, seconds };
    const what = JSON.stringify(body);
    if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/time-entries", {
        params: { path: { org_id: org }, header: { "idempotency-key": attempt.current.key } },
        body,
      });
      clear();
      await reloadTime(org);
      onSaved?.(worked);
    });
  };
  const start = (secs?: number) => startTimer(org, about, secs).then(clear);
  return (
    <>
      <form className="stack" onSubmit={submit} aria-label="Log time">
        {!on && <On {...{ org, project, task }} onProject={setProject} onTask={setTask} />}
        <DateInput
          label="Day"
          help="Today or earlier. Time cannot be written down ahead"
          value={worked}
          onChange={setWorked}
        />
        <TimeFields
          {...{ time, note, billable }}
          onTime={setTime}
          onNote={setNote}
          onBillable={setBillable}
        />
        <Problem>{problem}</Problem>
        <div className="row">
          <Button
            type="submit"
            kind="primary"
            tip="Adds it to your week. You can change it until you submit the week"
            isDisabled={busy || !project || !worked || !fits(seconds)}
          >
            Save time
          </Button>
          <Button
            tip="Counts from now on. A timer that already runs is stopped and saved first"
            isDisabled={busy || !project}
            onPress={() =>
              void run(async () => {
                try {
                  await start();
                } catch (e) {
                  // The one that runs was forgotten, and has to be put right first
                  if ((e as { code?: string }).code !== "timer_long") throw e;
                  setLong(true);
                }
              })
            }
          >
            Start timer
          </Button>
        </div>
      </form>
      <Dialog title="Your other timer" isOpen={long} onClose={() => setLong(false)}>
        <HowLong button="Save it and start" onSay={start} onDone={() => setLong(false)} />
      </Dialog>
    </>
  );
}

interface ChangeProps {
  org: string;
  entry: EntryView;
  onDone: () => void;
}

/** Time that nobody approved yet. */
export function ChangeTime({ org, entry, onDone }: ChangeProps) {
  const [project, setProject] = useState<string | null>(entry.project_id);
  const [task, setTask] = useState<string | null>(entry.task_id);
  const [worked, setWorked] = useState<string | null>(entry.worked_on);
  const [time, setTime] = useState(sayDuration(entry.seconds));
  const [note, setNote] = useState(entry.note ?? "");
  const [billable, setBillable] = useState(entry.billable);
  const [removing, setRemoving] = useState(false);
  const { busy, problem, run } = useAction();
  const against = useVersion(entry.version);
  const path = { org_id: org, entry_id: entry.id };
  const seconds = readDuration(time);
  const ready = project !== null && worked !== null && fits(seconds);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ready) return;
        void run(async () => {
          await against((version) =>
            api.PATCH("/v1/orgs/{org_id}/time-entries/{entry_id}", {
              params: { path, header: { "if-match": ifMatch(version) } },
              body: {
                project_id: project,
                task_id: task,
                worked_on: worked,
                // Shown in whole minutes. Left alone, the seconds stay as they were
                ...(time === sayDuration(entry.seconds) ? {} : { seconds }),
                billable,
                note: note.trim() || null,
              },
            }),
          );
          await reloadTime(org);
          onDone();
        });
      }}
    >
      <On {...{ org, project, task }} onProject={setProject} onTask={setTask} />
      <DateInput label="Day" value={worked} onChange={setWorked} />
      <TimeFields
        {...{ time, note, billable }}
        onTime={setTime}
        onNote={setNote}
        onBillable={setBillable}
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !ready}>
          Save
        </Button>
        <Button onPress={() => setRemoving(true)}>Delete</Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
      <Sure
        title="Delete this time?"
        button="Delete time"
        isOpen={removing}
        onClose={() => setRemoving(false)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/time-entries/{entry_id}", { params: { path } });
          await reloadTime(org);
          onDone();
        }}
      >
        <p>It cannot be brought back.</p>
      </Sure>
    </form>
  );
}

/** Taking back time that nobody approved yet. */
export function RemoveTime(p: { org: string; entry: EntryView | null; onClose: () => void }) {
  const { org, entry, onClose } = p;
  return (
    <Sure
      title={entry?.corrects_id ? "Delete this correction?" : "Delete this time?"}
      button={entry?.corrects_id ? "Delete correction" : "Delete time"}
      isOpen={entry !== null}
      onClose={onClose}
      onSure={async () => {
        if (!entry) return;
        await api.DELETE("/v1/orgs/{org_id}/time-entries/{entry_id}", {
          params: { path: { org_id: org, entry_id: entry.id } },
        });
        await reloadTime(org);
      }}
    >
      <p>
        {entry?.corrects_id
          ? "The approved time counts as it was before this correction."
          : "It cannot be brought back."}
      </p>
    </Sure>
  );
}

/** Time that was approved. It stays as it is, and new time holds the difference. */
export function CorrectTime({ org, entry, onDone }: ChangeProps) {
  const [time, setTime] = useState(sayDuration(entry.seconds));
  const [billable, setBillable] = useState(entry.billable);
  const [why, setWhy] = useState("");
  const [key] = useState(newKey);
  const { busy, problem, run } = useAction();
  const seconds = readDuration(time);
  const ready = typeof seconds === "number" && seconds <= 86_400 && why.trim() !== "";
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ready) return;
        void run(async () => {
          await data(
            api.POST("/v1/orgs/{org_id}/time-entries/{entry_id}/correct", {
              params: {
                path: { org_id: org, entry_id: entry.id },
                header: { "idempotency-key": key },
              },
              body: { seconds, billable, note: why.trim() },
            }),
          );
          await reloadTime(org);
          onDone();
        });
      }}
    >
      <p>
        Approved time stays as it was. Say what it should have been, and the difference is added on
        the same day for approval.
      </p>
      <Field
        label="It should have been"
        hint="Like 1h 30m. Write 0 to take it away"
        value={time}
        onChange={setTime}
        error={seconds === undefined ? "Write hours and minutes, like 1h 30m" : null}
        maxLength={20}
        autoFocus
      />
      <Check isSelected={billable} onChange={setBillable}>
        Billable to the client
      </Check>
      <Field
        label="Reason"
        help="Stays with the correction, for whoever approves it"
        value={why}
        onChange={setWhy}
        maxLength={LONGEST_NOTE}
        isRequired
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !ready}>
          Save correction
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
