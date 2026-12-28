/** Above the tasks: which ones to show, in what order, and the views saved of it. */
import {
  data,
  ifMatch,
  newKey,
  type Person,
  type ProjectView,
  type SavedView,
} from "@stratum/api-client";
import { Button, Check, type Choice, Dialog, Field, Input, Pick, PickSome } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api, reloadProject } from "./data.ts";
import { type Look, narrows, readLook, type Show, sameLook, USUAL, withoutFilter } from "./look.ts";
import { Problem, Sure } from "./parts.tsx";
import { PRIORITY } from "./task-words.tsx";

const ALL = "all";
const PLAN = "plan";
const NONE = "none";
const SORTS: Choice<string>[] = [
  { id: PLAN, text: "The plan" },
  { id: "number", text: "Number" },
  { id: "title", text: "Title" },
  { id: "status", text: "Status" },
  { id: "priority", text: "Priority" },
  { id: "start_on", text: "Start" },
  { id: "due_on", text: "Due" },
  { id: "estimate_secs", text: "Estimate" },
];
const COLUMNS: Choice<string>[] = [
  { id: "number", text: "Number" },
  { id: "status", text: "Status" },
  { id: "owner", text: "Owner" },
  { id: "contributors", text: "Contributors" },
  { id: "priority", text: "Priority" },
  { id: "start_on", text: "Start" },
  { id: "due_on", text: "Due" },
  { id: "estimate_secs", text: "Estimate" },
];
const DUE: Choice<string>[] = [
  { id: NONE, text: "Any day" },
  { id: "overdue", text: "Overdue" },
  { id: "today", text: "Today" },
  { id: "week", text: "This week" },
  { id: "undated", text: "No date" },
];

interface Props {
  org: string;
  view: ProjectView;
  people: Person[];
  nameOf: (id: string) => string;
  show: "list" | Show;
  look: Look;
  saved: SavedView | undefined;
  views: SavedView[];
  /** How many of all tasks are shown. Null while that is being found out. */
  count: [shown: number, all: number] | null;
  onLook: (look: Look) => void;
  onView: (view: SavedView | null) => void;
  children: ReactNode;
}

export function ViewBar(props: Props) {
  const { org, view, people, nameOf, show, look, saved, views, count, onLook, onView } = props;
  const [open, setOpen] = useState(false);
  const panel = useId();
  const set = (change: Look) => onLook(readLook({ ...look, ...change }));
  const filters = Object.keys(look).length - Object.keys(withoutFilter(look)).length;
  const names = new Map([
    ...view.statuses.map((s): [string, string] => [s.id, s.name]),
    ...view.labels.map((l): [string, string] => [l.id, l.name]),
  ]);
  /** Something removed since stays in a filter until the person takes it out. */
  const known = (choices: Choice<string>[], chosen: string[], gone: string) => [
    ...choices,
    ...chosen.filter((id) => !choices.some((c) => c.id === id)).map((id) => ({ id, text: gone })),
  ];
  const persons = (none: string) => [
    { id: "me", text: "Whoever is looking" },
    { id: NONE, text: none },
    ...people.map((p) => ({ id: p.user_id, text: nameOf(p.user_id) })),
  ];
  const own = view.fields.filter((f) => f.kind === "choice" || f.kind === "person");
  const way = look.sort?.startsWith("-") ? "-" : "";
  const sort = look.sort?.replace(/^-/, "") ?? PLAN;
  return (
    <section className="view-bar" aria-label="What to show">
      <div className="view-row">
        <Pick
          label="View"
          value={saved?.id ?? ALL}
          choices={[
            { id: ALL, text: "All tasks" },
            ...views.map((v) => ({
              id: v.id,
              text: v.name,
              content: (
                <span className="view-name">
                  {v.name} {!v.shared && <span className="quiet">only you</span>}
                </span>
              ),
            })),
          ]}
          onChange={(id) => onView(views.find((v) => v.id === id) ?? null)}
        />
        <Search value={look.q ?? ""} onChange={(q) => set({ q })} />
        <span className="filter-toggle" data-active={filters > 0 || undefined}>
          <Button
            aria-expanded={open}
            aria-controls={panel}
            tip="Changes only what you see. Save it as a view to use it again"
            onPress={() => setOpen(!open)}
          >
            <Glyph name="filter" size={16} />
            {filters > 0 ? `Filter and sort (${filters})` : "Filter and sort"}
          </Button>
        </span>
        {props.children}
      </div>
      <div id={panel} hidden={!open} className="view-panel">
        {open && (
          <>
            <PickSome
              label="Status"
              none="Any"
              value={look.status ?? []}
              choices={known(
                view.statuses.map((s) => ({ id: s.id, text: s.name })),
                look.status ?? [],
                "A removed status",
              )}
              onChange={(status) => set({ status })}
            />
            <PickSome
              label="Owner"
              help="With Whoever is looking, everyone who opens the view finds their own tasks"
              none="Anyone"
              value={look.owner ?? []}
              choices={known(persons("No owner"), look.owner ?? [], "Someone who left")}
              onChange={(owner) => set({ owner })}
            />
            <Pick
              label="Due"
              help="This week is from today to Sunday. Overdue leaves out what is done or cancelled"
              value={look.due === NONE ? "undated" : (look.due ?? NONE)}
              choices={DUE}
              onChange={(due) =>
                set({ due: due === NONE ? null : due === "undated" ? NONE : (due as "today") })
              }
            />
            <PickSome
              label="Priority"
              none="Any"
              value={(look.priority ?? []).map(String)}
              choices={PRIORITY.map((text, i) => ({ id: String(i), text }))}
              onChange={(p) => set({ priority: p.map(Number).sort() })}
            />
            {(view.labels.length > 0 || look.label) && (
              <PickSome
                label="Labels"
                none="Any"
                value={look.label ?? []}
                choices={known(
                  view.labels.map((l) => ({ id: l.id, text: names.get(l.id) ?? "" })),
                  look.label ?? [],
                  "A removed label",
                )}
                onChange={(label) => set({ label })}
              />
            )}
            {own.map((f) => {
              const mine = (look.field ?? []).filter((v) => v.startsWith(f.id));
              const chosen = mine.map((v) => v.slice(f.id.length + 1));
              const choices =
                f.kind === "person"
                  ? persons("Nobody")
                  : [
                      ...f.choices.map((c) => ({ id: c.id, text: c.name })),
                      { id: NONE, text: "None" },
                    ];
              return (
                <PickSome
                  key={f.id}
                  label={f.name}
                  none="Any"
                  value={chosen}
                  choices={known(choices, chosen, "A removed choice")}
                  onChange={(values) =>
                    set({
                      field: [
                        ...(look.field ?? []).filter((v) => !v.startsWith(f.id)),
                        ...values.map((v) => `${f.id}:${v}`),
                      ],
                    })
                  }
                />
              );
            })}
            {(show === "list" || show === "gantt") && (
              <>
                <Pick
                  label="In order of"
                  help="The plan is the order of the cards on the board, with subtasks under their task"
                  value={sort}
                  choices={known(
                    [
                      ...SORTS,
                      ...view.fields
                        .filter((f) => f.kind !== "person")
                        .map((f) => ({ id: f.id, text: f.name })),
                    ],
                    [sort],
                    "A removed field",
                  )}
                  onChange={(id) => set({ sort: id === PLAN ? null : id })}
                />
                {sort !== PLAN && (
                  <Pick
                    label="Direction"
                    help="Tasks where it is empty come last, either way round"
                    value={way || "+"}
                    choices={[
                      { id: "+", text: "Lowest first" },
                      { id: "-", text: "Highest first" },
                    ]}
                    onChange={(w) => set({ sort: `${w === "-" ? "-" : ""}${sort}` })}
                  />
                )}
                <Pick
                  label="In groups by"
                  value={look.group ?? NONE}
                  choices={known(
                    [
                      { id: NONE, text: "No groups" },
                      { id: "status", text: "Status" },
                      { id: "owner", text: "Owner" },
                      { id: "priority", text: "Priority" },
                      ...own.map((f) => ({ id: f.id, text: f.name })),
                    ],
                    look.group ? [look.group] : [],
                    "A removed field",
                  )}
                  onChange={(id) => set({ group: id === NONE ? null : id })}
                />
                {show === "list" && (
                  <PickSome
                    label="Columns"
                    none="Only the title"
                    value={look.columns ?? USUAL}
                    choices={known(
                      [...COLUMNS, ...view.fields.map((f) => ({ id: f.id, text: f.name }))],
                      look.columns ?? [],
                      "A removed field",
                    )}
                    onChange={(ids) => {
                      const all = [...COLUMNS.map((c) => c.id), ...view.fields.map((f) => f.id)];
                      set({ columns: all.filter((id) => ids.includes(id)) });
                    }}
                  />
                )}
              </>
            )}
          </>
        )}
      </div>
      <div className="view-row view-foot">
        <p className="quiet" role="status">
          {count && narrows(look) && `${count[0]} of ${count[1]} tasks`}
        </p>
        {narrows(look) && (
          <Button
            kind="quiet"
            tip="Shows every task again. Order, groups and columns stay"
            onPress={() => onLook(withoutFilter(look))}
          >
            Clear the filter
          </Button>
        )}
        <Keeping {...{ org, view, show, look, saved, onView }} />
      </div>
    </section>
  );
}

/** Asks only once the typing pauses. */
function Search({ value, onChange }: { value: string; onChange: (q: string) => void }) {
  const [typed, setTyped] = useState(value);
  const told = useRef(value);
  useEffect(() => {
    // From elsewhere, such as another view
    if (value !== told.current) {
      told.current = value;
      setTyped(value);
    }
  }, [value]);
  const latest = useRef(onChange);
  latest.current = onChange;
  useEffect(() => {
    const wanted = typed.trim();
    if (wanted === told.current) return;
    const timer = setTimeout(() => {
      told.current = wanted;
      latest.current(wanted);
    }, 250);
    return () => clearTimeout(timer);
  }, [typed]);
  return (
    <span className="input-lead view-find">
      <Glyph name="search" size={16} />
      <Input
        type="search"
        aria-label="Find in these tasks"
        placeholder="Find"
        value={typed}
        maxLength={200}
        onChange={(e) => setTyped(e.target.value)}
      />
    </span>
  );
}

// --- saving -----------------------------------------------------------------

type KeepingProps = Pick_<Props, "org" | "view" | "show" | "look" | "saved" | "onView">;
/** TypeScript's own Pick, which the control of that name hides here. */
type Pick_<T, K extends keyof T> = { [P in K]: T[P] };

function Keeping({ org, view, show, look, saved, onView }: KeepingProps) {
  const [asking, setAsking] = useState<"new" | "edit" | "remove" | null>(null);
  const { busy, problem, run } = useAction();
  const attempt = useRef({ what: "", key: "" });
  const path = { org_id: org, project_id: view.id };
  const shares = view.actions.includes("can_edit_any_task");
  const changed = saved ? !sameLook(look, readLook(saved.settings)) : Object.keys(look).length > 0;
  const may = saved && (!saved.shared || shares) && !view.archived_at;
  const settings = { ...look, show };

  const put = async (now: SavedView, change: Partial<Pick_<SavedView, "name" | "shared">>) =>
    data(
      api.PUT("/v1/orgs/{org_id}/projects/{project_id}/views/{view_id}", {
        params: {
          path: { ...path, view_id: now.id },
          header: { "if-match": ifMatch(now.version) },
        },
        body: { name: now.name, shared: now.shared, settings: now.settings, ...change },
      }),
    );
  const add = async (name: string, shared: boolean) => {
    const body = { name, shared, settings };
    const what = JSON.stringify(body);
    if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
    return data(
      api.POST("/v1/orgs/{org_id}/projects/{project_id}/views", {
        params: { path, header: { "idempotency-key": attempt.current.key } },
        body,
      }),
    );
  };
  const done = async (now: SavedView | null) => {
    await reloadProject(org, view.id);
    onView(now);
    setAsking(null);
  };
  if (view.archived_at) return null;
  return (
    <>
      {may && changed && (
        <Button
          kind="quiet"
          tip={
            saved.shared
              ? "Changes this view for everyone on the project"
              : "Keeps what you see now in this view"
          }
          isDisabled={busy}
          onPress={() => void run(async () => done(await put({ ...saved, settings }, {})))}
        >
          Save changes
        </Button>
      )}
      {changed && (
        <Button
          kind="quiet"
          tip="Keeps this filter, order, groups and columns under a name"
          onPress={() => setAsking("new")}
        >
          Save as a view
        </Button>
      )}
      {may && !changed && (
        <>
          <Button
            kind="quiet"
            tip={
              shares
                ? "Change its name, or whether everyone on the project sees it"
                : "Only you see this view"
            }
            onPress={() => setAsking("edit")}
          >
            Rename view
          </Button>
          <Button
            kind="quiet"
            tip={
              saved.shared
                ? "Removes it for everyone on the project. The tasks stay"
                : "Removes only the view. The tasks stay"
            }
            onPress={() => setAsking("remove")}
          >
            Delete view
          </Button>
        </>
      )}
      <Problem>{problem}</Problem>
      <Dialog
        title={asking === "edit" ? "Rename view" : "Save as a view"}
        isOpen={asking === "new" || asking === "edit"}
        onClose={() => setAsking(null)}
      >
        <Naming
          name={asking === "edit" ? (saved?.name ?? "") : ""}
          shared={asking === "edit" && (saved?.shared ?? false)}
          mayShare={shares}
          onSave={async (name, shared) =>
            done(
              asking === "edit" && saved
                ? await put(saved, { name, shared })
                : await add(name, shared),
            )
          }
        />
      </Dialog>
      <Sure
        title={`Delete ${saved?.name}?`}
        button="Delete view"
        isOpen={asking === "remove"}
        onClose={() => setAsking(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}/views/{view_id}", {
            params: { path: { ...path, view_id: saved?.id ?? "" } },
          });
          await done(null);
        }}
      >
        <p>
          {saved?.shared && "It goes for everyone on the project. "}
          The tasks themselves stay.
        </p>
      </Sure>
    </>
  );
}

interface NamingProps {
  name: string;
  shared: boolean;
  mayShare: boolean;
  onSave: (name: string, shared: boolean) => Promise<void>;
}

function Naming(props: NamingProps) {
  const [name, setName] = useState(props.name);
  const [shared, setShared] = useState(props.shared);
  const { busy, problem, run } = useAction();
  const save = (e: FormEvent) => {
    e.preventDefault();
    void run(() => props.onSave(name.trim(), shared));
  };
  return (
    <form className="stack" onSubmit={save}>
      <Field label="Name" value={name} onChange={setName} maxLength={60} autoFocus />
      {props.mayShare && (
        <Check
          isSelected={shared}
          onChange={setShared}
          help="Only leads and managers can then change or delete it"
        >
          Everyone on the project sees it
        </Check>
      )}
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !name.trim()}>
        Save
      </Button>
    </form>
  );
}
