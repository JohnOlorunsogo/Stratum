/** What can be done with many tasks at once, and taking it back. */
import {
  type BulkValues,
  data,
  type Fit,
  newKey,
  type Outcome,
  type Person,
  type ProjectView,
  type Task,
  type TaskChange,
} from "@stratum/api-client";
import { readDuration, sayDuration } from "@stratum/shared/duration";
import { Button, DateInput, Dialog, Find, Notice, Pick, PickSome, StatusMark } from "@stratum/ui";
import { Glyph, type GlyphName } from "@stratum/ui/art";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useAction, words } from "./action.ts";
import { CustomFields } from "./custom-fields.tsx";
import { api, everyProjectQuery, projectQuery, reloadTasks } from "./data.ts";
import { Problem, Sure, when } from "./parts.tsx";
import { type Save, Typed } from "./task-inputs.tsx";
import { FIELDS, PRIORITY } from "./task-words.tsx";

/** The server takes no more at once. */
const MOST = 200;

interface Props {
  org: string;
  view: ProjectView;
  tasks: Task[];
  people: Person[];
  nameOf: (id: string) => string;
  onClear: () => void;
}

type Doing = "change" | "move" | "copy" | "delete" | "undo" | null;

interface Done {
  /** What happened, for one task and for many. */
  said: (count: string) => string;
  outcome: Outcome;
  to?: { id: string; name: string };
}

const count = (n: number) => (n === 1 ? "1 task" : `${n} tasks`);

const recentQuery = (org_id: string, project_id: string) =>
  queryOptions({
    queryKey: ["project", org_id, project_id, "bulk"],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/bulk-changes", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

const picked = (tasks: Task[]) => tasks.map((t) => ({ id: t.id, version: t.version }));

export function BulkBar({ org, view, tasks, people, nameOf, onClear }: Props) {
  const [doing, setDoing] = useState<Doing>(null);
  const [done, setDone] = useState<Done | null>(null);
  // As they were when the person began. Saving against newer ones would hide what others changed
  const [held, setHeld] = useState<Task[]>([]);
  const recent = useQuery(recentQuery(org, view.id));
  // What it was stays, so a dialog keeps its words while it closes
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  const start = (what: Doing) => {
    setHeld(tasks);
    setDoing(what);
    setOpen(true);
  };
  const path = { org_id: org, project_id: view.id };

  async function finish(result: Done) {
    setDone(result);
    close();
    onClear();
    await Promise.all([
      reloadTasks(org, view.id),
      ...(result.to ? [reloadTasks(org, result.to.id)] : []),
    ]);
  }
  const undo = async (id: string) => {
    const other = done?.to?.id ?? recent.data?.find((c) => c.id === id)?.to_project_id;
    const outcome = await data(
      api.POST("/v1/orgs/{org_id}/bulk-changes/{change_id}/undo", {
        params: { path: { org_id: org, change_id: id } },
      }),
    );
    await finish({ said: (n) => `Undone for ${n}.`, outcome });
    if (other) await reloadTasks(org, other);
  };

  const may = (action: string) => view.actions.includes(action);
  const tooMany = tasks.length > MOST;
  const act = (what: Doing, text: string, glyph: GlyphName, tip: string) => (
    <Button tip={tip} isDisabled={tooMany} onPress={() => start(what)}>
      <Glyph name={glyph} size={16} />
      {text}
    </Button>
  );
  return (
    <>
      {done && (
        <Result
          key={done.outcome.id ?? "nothing"}
          {...done}
          org={org}
          code={view.code}
          onUndo={undo}
          onClose={() => setDone(null)}
        />
      )}
      {!done && tasks.length === 0 && (recent.data?.length ?? 0) > 0 && (
        <p className="bulk-undo">
          <Button
            kind="quiet"
            tip="Lists what you changed, moved, copied or deleted in the last 24 hours"
            onPress={() => start("undo")}
          >
            <Glyph name="undo" size={16} />
            Undo a change to many tasks
          </Button>
        </p>
      )}
      {tasks.length > 0 && (
        <section className="bulk-bar" aria-label="Chosen tasks">
          <p className="bulk-count" role="status">
            <strong>{count(tasks.length)}</strong> chosen
            {tooMany && `. At most ${MOST} can change at once`}
          </p>
          {act(
            "change",
            "Change",
            "edit",
            "Gives them all the same status, owner, dates or other values",
          )}
          {may("can_edit_any_task") &&
            act(
              "move",
              "Move",
              "move",
              "To another project, with their subtasks. They get new numbers",
            )}
          {may("can_create_task") &&
            act("copy", "Copy", "files", "Into this project or another one, with their subtasks")}
          {act("delete", "Delete", "trash", "To the trash with their subtasks, for 30 days")}
          <Button kind="quiet" tip="Unticks them. No task changes" onPress={onClear}>
            <Glyph name="close" size={16} />
            Clear
          </Button>
        </section>
      )}
      <Dialog
        title={`Change ${count(held.length)}`}
        isOpen={open && doing === "change"}
        onClose={close}
      >
        <Change
          {...{ view, tasks: held, people, nameOf }}
          onSave={async (values, key) =>
            finish({
              said: (n) => `${n} changed.`,
              outcome: await data(
                api.POST("/v1/orgs/{org_id}/projects/{project_id}/bulk-edit", {
                  params: { path, header: { "idempotency-key": key } },
                  body: { tasks: picked(held), values },
                }),
              ),
            })
          }
        />
      </Dialog>
      <Dialog
        title={`${doing === "copy" ? "Copy" : "Move"} ${count(held.length)}`}
        isOpen={open && (doing === "move" || doing === "copy")}
        onClose={close}
      >
        <Elsewhere
          {...{ org, view, tasks: held, nameOf }}
          copying={doing === "copy"}
          onSave={async (to, statuses, key) => {
            const body = { tasks: picked(held), to_project_id: to.id, statuses };
            const params = { path, header: { "idempotency-key": key } };
            const copying = doing === "copy";
            const outcome = await data(
              copying
                ? api.POST("/v1/orgs/{org_id}/projects/{project_id}/bulk-copy", { params, body })
                : api.POST("/v1/orgs/{org_id}/projects/{project_id}/bulk-move", { params, body }),
            );
            const verb = copying ? "copied" : "moved";
            await finish({
              said: (n) => (to.id === view.id ? `${n} ${verb}.` : `${n} ${verb} to ${to.name}.`),
              outcome,
              ...(to.id === view.id ? {} : { to }),
            });
          }}
        />
      </Dialog>
      <Sure
        title={`Delete ${count(held.length)}?`}
        button={`Delete ${count(held.length)}`}
        isOpen={open && doing === "delete"}
        onClose={close}
        onSure={async () =>
          finish({
            said: (n) => `${n} deleted.`,
            outcome: await data(
              api.POST("/v1/orgs/{org_id}/projects/{project_id}/bulk-trash", {
                params: { path },
                body: { tasks: picked(held) },
              }),
            ),
          })
        }
      >
        <p>
          Their subtasks go with them. You can restore them from the project’s trash for 30 days.
        </p>
      </Sure>
      <Dialog title="Undo a change to many tasks" isOpen={open && doing === "undo"} onClose={close}>
        <Recent changes={recent.data ?? []} onUndo={undo} />
      </Dialog>
    </>
  );
}

// --- what came of it ----------------------------------------------------------

interface ResultProps extends Done {
  org: string;
  code: string;
  onUndo: (id: string) => Promise<void>;
  onClose: () => void;
}

function Result({ org, code, said, outcome, to, onUndo, onClose }: ResultProps) {
  const { busy, problem, run } = useAction();
  const box = useRef<HTMLDivElement>(null);
  // The bar it came from is gone, and the focus with it
  useEffect(() => box.current?.focus(), []);
  const { id, tasks, skipped } = outcome;
  return (
    <div ref={box} tabIndex={-1} className="bulk-result">
      <Notice tone={skipped.length > 0 ? "problem" : "plain"}>
        <p>
          <strong>{said(count(tasks))}</strong>{" "}
          {to && (
            <Link to="/o/$org/p/$project" params={{ org, project: to.id }}>
              Open {to.name}
            </Link>
          )}
        </p>
        {skipped.length > 0 && (
          <>
            <p>
              {count(skipped.length)} stayed as {skipped.length === 1 ? "it was" : "they were"}:
            </p>
            <ul className="skipped">
              {skipped.map((s) => (
                <li key={s.task_id}>
                  {s.number && (
                    <span className="code">
                      {code}-{s.number}
                    </span>
                  )}{" "}
                  {s.title} {s.title && "· "}
                  {s.detail}
                </li>
              ))}
            </ul>
          </>
        )}
        <Problem>{problem}</Problem>
        <div className="row">
          {id && (
            <Button
              tip="Possible for 24 hours. What someone changed since stays as it is"
              isDisabled={busy}
              onPress={() => void run(() => onUndo(id))}
            >
              Undo
            </Button>
          )}
          <Button kind="quiet" onPress={onClose}>
            Dismiss
          </Button>
        </div>
      </Notice>
    </div>
  );
}

const DID = {
  edit: "changed",
  move: "moved",
  copy: "copied",
  trash: "deleted",
  plan: "rescheduled",
} as const;

interface RecentProps {
  changes: { id: string; kind: keyof typeof DID; tasks: number; at: string }[];
  onUndo: (id: string) => Promise<void>;
}

function Recent({ changes, onUndo }: RecentProps) {
  const { busy, problem, run } = useAction();
  return (
    <>
      <p>What you did in the last 24 hours. Undo leaves alone what someone changed since.</p>
      <Problem>{problem}</Problem>
      <ul className="recent">
        {changes.map((c) => (
          <li key={c.id}>
            <span>
              {count(c.tasks)} {DID[c.kind]}, {when(c.at)}
            </span>
            <Button isDisabled={busy} onPress={() => void run(() => onUndo(c.id))}>
              Undo
              <span className="visually-hidden">
                : {count(c.tasks)} {DID[c.kind]}
              </span>
            </Button>
          </li>
        ))}
      </ul>
    </>
  );
}

// --- change -------------------------------------------------------------------

interface ChangeProps extends Omit<Props, "org" | "onClear"> {
  onSave: (values: BulkValues, key: string) => Promise<void>;
}

const NOBODY = "nobody";

function Change({ view, tasks, people, nameOf, onSave }: ChangeProps) {
  const leads = view.actions.includes("can_edit_any_task");
  const [chosen, setChosen] = useState<string[]>([]);
  // What every chosen task will have. Shaped like a task, so its inputs are those of one
  const [draft, setDraft] = useState<Task>(() => ({
    ...(tasks[0] as Task),
    status_id: view.statuses[0]?.id ?? "",
    priority: 2,
    owner_id: null,
    start_on: null,
    due_on: null,
    estimate_secs: null,
    custom: {},
  }));
  const [lists, setLists] = useState<Record<string, string[]>>({});
  const { busy, problem, run } = useAction();
  const [unread, setUnread] = useState(false);
  const key = useRef(newKey());
  const save: Save = async (_, change: TaskChange) => {
    key.current = newKey();
    setDraft((d) => ({ ...d, ...change, custom: { ...d.custom, ...change.custom } }) as Task);
    return true;
  };
  const set = (change: TaskChange) => void save(draft, change);

  const labels = view.labels.map((l) => ({ id: l.id, text: l.name }));
  const persons = people.map((p) => ({ id: p.user_id, text: nameOf(p.user_id) }));
  const some = (id: string, label: string, choices: typeof labels) => (
    <PickSome
      label={label}
      none="None yet"
      value={lists[id] ?? []}
      choices={choices}
      onChange={(ids) => {
        key.current = newKey();
        setLists((l) => ({ ...l, [id]: ids }));
      }}
    />
  );
  const fields: { id: string; text: string; input: ReactNode }[] = [
    {
      id: "status_id",
      text: "Status",
      input: (
        <Pick
          label="Status"
          value={draft.status_id}
          choices={view.statuses.map((s) => ({
            id: s.id,
            text: s.name,
            content: <StatusMark category={s.category} name={s.name} />,
          }))}
          onChange={(status_id) => set({ status_id })}
        />
      ),
    },
    {
      id: "priority",
      text: "Priority",
      input: (
        <Pick
          label="Priority"
          value={String(draft.priority)}
          choices={PRIORITY.map((text, i) => ({ id: String(i), text }))}
          onChange={(p) => set({ priority: Number(p) })}
        />
      ),
    },
    ...(leads
      ? [
          {
            id: "owner_id",
            text: "Owner",
            input: (
              <Pick
                label="Owner"
                value={draft.owner_id ?? NOBODY}
                choices={[{ id: NOBODY, text: "No owner" }, ...persons]}
                onChange={(id) => set({ owner_id: id === NOBODY ? null : id })}
              />
            ),
          },
          {
            id: "add_contributor_ids",
            text: "Add contributors",
            input: some("add_contributor_ids", "Add contributors", persons),
          },
          {
            id: "remove_contributor_ids",
            text: "Take off contributors",
            input: some("remove_contributor_ids", "Take off contributors", persons),
          },
          ...(["start_on", "due_on"] as const).map((f) => ({
            id: f,
            text: FIELDS[f] as string,
            input: (
              <DateInput
                label={FIELDS[f] as string}
                value={draft[f]}
                onChange={(day) => set({ [f]: day })}
              />
            ),
          })),
        ]
      : []),
    {
      id: "estimate_secs",
      text: "Estimate",
      input: (
        <Typed
          label="Estimate"
          hint="Like 2h 30m or 1.5"
          wants="Write hours and minutes, like 2h 30m"
          maxLength={20}
          task={draft}
          value={draft.estimate_secs}
          read={readDuration}
          say={sayDuration}
          isDisabled={false}
          save={(_, estimate_secs) => set({ estimate_secs })}
        />
      ),
    },
    ...(labels.length > 0
      ? [
          {
            id: "add_label_ids",
            text: "Add labels",
            input: some("add_label_ids", "Add labels", labels),
          },
          {
            id: "remove_label_ids",
            text: "Take off labels",
            input: some("remove_label_ids", "Take off labels", labels),
          },
        ]
      : []),
    ...view.fields.map((f) => ({
      id: f.id,
      text: f.name,
      input: (
        <CustomFields fields={[f]} task={draft} isDisabled={false} {...{ people, nameOf, save }} />
      ),
    })),
  ];

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    // Something that cannot be read never reached the draft, and would clear the field everywhere
    const invalid = e.currentTarget.querySelector<HTMLElement>("[data-invalid] input");
    setUnread(invalid !== null);
    if (invalid) return invalid.focus();
    const own = new Set(view.fields.map((f) => f.id));
    const values: Record<string, unknown> = {};
    for (const id of chosen) {
      if (own.has(id))
        values.custom = { ...(values.custom as object), [id]: draft.custom[id] ?? null };
      else values[id] = id in draft ? draft[id as keyof Task] : (lists[id] ?? []);
    }
    void run(() => onSave(values as BulkValues, key.current));
  };
  return (
    <form className="stack" onSubmit={submit}>
      <PickSome
        label="What to change"
        none="Choose fields"
        value={chosen}
        choices={fields.map(({ id, text }) => ({ id, text }))}
        onChange={(ids) => {
          key.current = newKey();
          setChosen(ids);
        }}
      />
      {fields
        .filter((f) => chosen.includes(f.id))
        .map((f) => (
          <div key={f.id}>{f.input}</div>
        ))}
      {chosen.length > 0 && (
        <p className="quiet">Every chosen task gets these. A field left empty is cleared.</p>
      )}
      {unread && <Problem>One of the values cannot be read</Problem>}
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || chosen.length === 0}>
        Change {count(tasks.length)}
      </Button>
    </form>
  );
}

// --- move and copy ------------------------------------------------------------

interface ElsewhereProps extends Pick_<Props, "org" | "view" | "tasks" | "nameOf"> {
  copying: boolean;
  onSave: (
    to: { id: string; name: string },
    statuses: Record<string, string>,
    key: string,
  ) => Promise<void>;
}
/** TypeScript's own Pick, which the control of that name hides here. */
type Pick_<T, K extends keyof T> = { [P in K]: T[P] };

function Elsewhere({ org, view, tasks, nameOf, copying, onSave }: ElsewhereProps) {
  const [target, setTarget] = useState<string | null>(copying ? view.id : null);
  const [statuses, setStatuses] = useState<Record<string, string>>({});
  const projects = useQuery(everyProjectQuery(org));
  const ids = tasks.map((t) => t.id).sort();
  const fit = useQuery({
    queryKey: ["fit", org, view.id, target, ids],
    queryFn: () =>
      data(
        api.POST("/v1/orgs/{org_id}/projects/{project_id}/bulk-fit", {
          params: { path: { org_id: org, project_id: view.id } },
          body: { task_ids: ids, to_project_id: target as string },
        }),
      ),
    enabled: target !== null,
    gcTime: 0,
  });
  const there = useQuery({ ...projectQuery(org, target ?? ""), enabled: target !== null });
  const { busy, problem, run } = useAction();
  const attempt = useRef({ what: "", key: "" });
  const verb = copying ? "Copy" : "Move";
  const choices = (projects.data ?? [])
    .filter((p) => copying || p.id !== view.id)
    .map((p) => ({ id: p.id, text: `${p.code} ${p.name}` }));
  const to = there.data;
  return (
    <div className="stack">
      <Find
        label="Project"
        hint={projects.isPending ? "Loading the projects" : "Type part of its name"}
        value={target}
        choices={choices}
        onChange={(id) => {
          setTarget(id);
          setStatuses({});
        }}
      />
      {fit.error && <Problem>{words(fit.error)}</Problem>}
      {target && fit.isPending && <p role="status">Checking what fits there</p>}
      {fit.data && to && (
        <>
          {fit.data.tasks > tasks.length && (
            <p>With their subtasks these are {count(fit.data.tasks)}.</p>
          )}
          {to.id !== view.id && (
            <>
              <fieldset className="matches">
                <legend>Statuses there</legend>
                {fit.data.statuses.map(({ before, after }) => (
                  <Pick
                    key={before.id}
                    label={`${before.name} becomes`}
                    value={statuses[before.id] ?? after.id}
                    choices={to.statuses.map((s) => ({
                      id: s.id,
                      text: s.name,
                      content: <StatusMark category={s.category} name={s.name} />,
                    }))}
                    onChange={(id) => setStatuses((s) => ({ ...s, [before.id]: id }))}
                  />
                ))}
              </fieldset>
              <Left fit={fit.data} nameOf={nameOf} />
            </>
          )}
        </>
      )}
      <Problem>{problem}</Problem>
      <Button
        kind="primary"
        isDisabled={busy || !fit.data || !to}
        onPress={() => {
          if (!to) return;
          const what = JSON.stringify([to.id, statuses, picked(tasks)]);
          if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
          void run(() => onSave({ id: to.id, name: to.name }, statuses, attempt.current.key));
        }}
      >
        {verb} {count(fit.data?.tasks ?? tasks.length)}
      </Button>
    </div>
  );
}

/** What cannot come along. */
function Left({ fit, nameOf }: { fit: Fit; nameOf: (id: string) => string }) {
  const lines = [
    ...fit.owners.map((p) => ({
      id: `owner ${p.user_id}`,
      text: `${nameOf(p.user_id)} is not on that project, so ${count(p.tasks)} will have no owner`,
    })),
    ...fit.contributors.map((p) => ({
      id: `helper ${p.user_id}`,
      text: `${nameOf(p.user_id)} stops being a contributor on ${count(p.tasks)}`,
    })),
    ...fit.fields.map((f) => ({
      id: `field ${f.name}`,
      text: `${f.name} is dropped from ${count(f.tasks)}`,
    })),
    ...fit.labels.map((l) => ({
      id: `label ${l.name}`,
      text: `The label ${l.name} is dropped from ${count(l.tasks)}`,
    })),
    ...(fit.dependencies > 0
      ? [
          {
            id: "dependencies",
            text: `${fit.dependencies === 1 ? "1 dependency" : `${fit.dependencies} dependencies`} on tasks that stay behind ${fit.dependencies === 1 ? "is" : "are"} dropped`,
          },
        ]
      : []),
    ...(fit.repeating > 0
      ? [
          {
            id: "repeating",
            text: `${count(fit.repeating)} no longer ${fit.repeating === 1 ? "repeats" : "repeat"}`,
          },
        ]
      : []),
  ];
  if (lines.length === 0) return <p className="quiet">Everything else comes along.</p>;
  return (
    <Notice tone="problem">
      <p>
        <strong>Not everything fits there:</strong>
      </p>
      <ul className="skipped">
        {lines.map((l) => (
          <li key={l.id}>{l.text}</li>
        ))}
      </ul>
    </Notice>
  );
}
