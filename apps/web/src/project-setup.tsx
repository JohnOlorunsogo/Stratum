/** How a project is set up, and how it ends. */
import {
  data,
  ifMatch,
  type Label,
  newKey,
  type ProjectView,
  type Status,
} from "@stratum/api-client";
import { merge } from "@stratum/shared/merge";
import { Button, type Category, Dialog, Field, Pick, StatusMark } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { calendarsQuery } from "./calendars.tsx";
import {
  api,
  meQuery,
  projectQuery,
  queries,
  reloadProject,
  reloadTasks,
  useLiveProject,
} from "./data.ts";
import { download } from "./download.ts";
import { Problem, Section, Sure } from "./parts.tsx";
import { Loading, ProjectHead } from "./project.tsx";
import { Fields } from "./project-fields.tsx";

export function ProjectSetup({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const { data: view, error } = useQuery(projectQuery(org, project));
  if (error) throw error;
  if (!view) return <Loading />;
  const leads = view.actions.includes("can_manage");
  const keepsLabels = view.actions.includes("can_edit_any_task");
  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view} page="Setup" />
      {leads && !view.archived_at && <Statuses org={org} view={view} />}
      {leads && !view.archived_at && <WorkingDays org={org} view={view} />}
      {leads && !view.archived_at && <Fields org={org} view={view} />}
      {keepsLabels && <Labels org={org} project={project} labels={view.labels} />}
      {leads && <Ending org={org} view={view} />}
      {!leads && !keepsLabels && <p>Leads and managers of this project can change its setup.</p>}
    </section>
  );
}

const USUAL = "usual";

function WorkingDays({ org, view }: { org: string; view: ProjectView }) {
  const { data: calendars } = useQuery(calendarsQuery(org));
  const { busy, problem, run } = useAction();
  if (!calendars || calendars.length === 0) return null;
  const usual = calendars.find((c) => c.is_default)?.name ?? "Monday to Friday";
  return (
    <Section title="Working days" about="The days the plan counts, and the holidays it skips.">
      <Pick
        label="Calendar"
        help="Administrators keep the calendars, under Settings. Changing it here moves no task"
        value={view.calendar_id ?? USUAL}
        choices={[
          { id: USUAL, text: `The usual one, ${usual}` },
          ...calendars.map((c) => ({ id: c.id, text: c.name })),
        ]}
        isDisabled={busy}
        onChange={(id) =>
          void run(async () => {
            const change = { calendar_id: id === USUAL ? null : id };
            await merge(view, change, (version) =>
              data(
                api.PATCH("/v1/orgs/{org_id}/projects/{project_id}", {
                  params: {
                    path: { org_id: org, project_id: view.id },
                    header: { "if-match": ifMatch(version) },
                  },
                  body: change,
                }),
              ),
            );
            await reloadProject(org, view.id);
          })
        }
      />
      <Problem>{problem}</Problem>
    </Section>
  );
}

// --- statuses ---------------------------------------------------------------

const KINDS: Record<Category, [name: string, means: string]> = {
  backlog: ["Backlog", "not planned yet"],
  ready: ["Ready", "can be started"],
  active: ["Active", "being worked on"],
  done: ["Done", "finished"],
  cancelled: ["Cancelled", "will not happen"],
};

function Statuses({ org, view }: { org: string; view: ProjectView }) {
  const path = { org_id: org, project_id: view.id };
  const [name, setName] = useState("");
  const [category, setCategory] = useState<Category>("active");
  const [renaming, setRenaming] = useState<Status | null>(null);
  const [going, setGoing] = useState<Status | null>(null);
  const [moveTo, setMoveTo] = useState("");
  const [said, setSaid] = useState("");
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const { statuses } = view;

  const move = (from: number, by: -1 | 1) => {
    const ids = statuses.map((s) => s.id);
    const [moved] = ids.splice(from, 1);
    ids.splice(from + by, 0, moved as string);
    void run(async () => {
      await api.PUT("/v1/orgs/{org_id}/projects/{project_id}/statuses/order", {
        params: { path },
        body: { ids },
      });
      await reloadProject(org, view.id);
      setSaid(`${statuses[from]?.name} is now number ${from + by + 1} of ${ids.length}`);
    });
  };
  const add = (e: FormEvent) => {
    e.preventDefault();
    const body = { name: name.trim(), category };
    if (!body.name) return;
    const what = JSON.stringify(body);
    if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/projects/{project_id}/statuses", {
        params: { path, header: { "idempotency-key": attempt.current.key } },
        body,
      });
      attempt.current = { what: "", key: "" };
      setName("");
      await reloadProject(org, view.id);
    });
  };
  return (
    <Section
      title="Statuses"
      about="The steps a task goes through, in the order the board shows them. The kind tells reports what a step means."
    >
      <ol className="lines lines-tools" aria-label="Statuses">
        {statuses.map((s, i) => (
          <li key={s.id}>
            <StatusMark category={s.category} name={s.name} />
            <div className="row">
              <Button
                kind="quiet"
                aria-label={`Move ${s.name} up`}
                tip="Earlier in the list, and further left on the board"
                isDisabled={busy || i === 0}
                onPress={() => move(i, -1)}
              >
                <span aria-hidden="true">↑</span>
              </Button>
              <Button
                kind="quiet"
                aria-label={`Move ${s.name} down`}
                tip="Later in the list, and further right on the board"
                isDisabled={busy || i === statuses.length - 1}
                onPress={() => move(i, 1)}
              >
                <span aria-hidden="true">↓</span>
              </Button>
              <Button kind="quiet" aria-label={`Rename ${s.name}`} onPress={() => setRenaming(s)}>
                Rename
              </Button>
              <Button
                kind="quiet"
                aria-label={`Remove ${s.name}`}
                tip="Asks first where its tasks should go"
                onPress={() => {
                  const left = statuses.filter((x) => x.id !== s.id);
                  setMoveTo((left.find((x) => x.category === s.category) ?? left[0])?.id ?? "");
                  setGoing(s);
                }}
              >
                Remove
              </Button>
            </div>
          </li>
        ))}
      </ol>
      <p className="visually-hidden" role="status">
        {said}
      </p>
      <form className="inline-form" onSubmit={add}>
        <div className="pair">
          <Field label="New status" value={name} onChange={setName} maxLength={60} />
          <Pick
            label="Kind"
            help="What the status means, whatever it is called. It cannot be changed later"
            value={category}
            choices={Object.entries(KINDS).map(([id, [text]]) => ({ id: id as Category, text }))}
            onChange={setCategory}
          />
        </div>
        <Button
          type="submit"
          tip="Takes its place after the last status of its kind"
          isDisabled={busy || !name.trim()}
        >
          Add status
        </Button>
      </form>
      <p className="quiet under-form">
        {KINDS[category][0]}: {KINDS[category][1]}.
      </p>
      <Problem>{problem}</Problem>
      <Dialog title="Rename status" isOpen={renaming !== null} onClose={() => setRenaming(null)}>
        {renaming && (
          <Rename
            name={renaming.name}
            longest={60}
            onSave={async (name) => {
              await api.PUT("/v1/orgs/{org_id}/projects/{project_id}/statuses/{status_id}", {
                params: { path: { ...path, status_id: renaming.id } },
                body: { name },
              });
              await reloadProject(org, view.id);
              setRenaming(null);
            }}
          />
        )}
      </Dialog>
      <Sure
        title={`Remove ${going?.name}?`}
        button="Remove status"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}/statuses/{status_id}", {
            params: { path: { ...path, status_id: going?.id ?? "" }, query: { move_to: moveTo } },
          });
          await reloadTasks(org, view.id);
        }}
      >
        <Pick
          label="Its tasks go to"
          value={moveTo}
          choices={statuses
            .filter((s) => s.id !== going?.id)
            .map((s) => ({
              id: s.id,
              text: s.name,
              content: <StatusMark category={s.category} name={s.name} />,
            }))}
          onChange={setMoveTo}
        />
      </Sure>
    </Section>
  );
}

// --- labels -----------------------------------------------------------------

function Labels({ org, project, labels }: { org: string; project: string; labels: Label[] }) {
  const path = { org_id: org, project_id: project };
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState<Label | null>(null);
  const [going, setGoing] = useState<Label | null>(null);
  const attempt = useRef({ name: "", key: "" });
  const { busy, problem, run } = useAction();
  const add = (e: FormEvent) => {
    e.preventDefault();
    const wanted = name.trim();
    if (!wanted) return;
    if (attempt.current.name !== wanted) attempt.current = { name: wanted, key: newKey() };
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/projects/{project_id}/labels", {
        params: { path, header: { "idempotency-key": attempt.current.key } },
        body: { name: wanted },
      });
      attempt.current = { name: "", key: "" };
      setName("");
      await reloadProject(org, project);
    });
  };
  return (
    <Section title="Labels" about="Sort tasks your own way. Only this project uses them.">
      {labels.length === 0 && <p>No labels yet.</p>}
      <ul className="lines" aria-label="Labels">
        {labels.map((l) => (
          <li key={l.id}>
            <span className="tag">{l.name}</span>
            <div className="row">
              <Button
                kind="quiet"
                tip="Changes it on every task that has it"
                aria-label={`Rename ${l.name}`}
                onPress={() => setRenaming(l)}
              >
                Rename
              </Button>
              <Button
                kind="quiet"
                tip="Takes it off every task that has it. Asks first"
                aria-label={`Remove ${l.name}`}
                onPress={() => setGoing(l)}
              >
                Remove
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <form className="inline-form" onSubmit={add}>
        <Field label="New label" value={name} onChange={setName} maxLength={50} />
        <Button
          type="submit"
          tip="Everyone who can change a task can then put it on"
          isDisabled={busy || !name.trim()}
        >
          Add label
        </Button>
      </form>
      <Problem>{problem}</Problem>
      <Dialog title="Rename label" isOpen={renaming !== null} onClose={() => setRenaming(null)}>
        {renaming && (
          <Rename
            name={renaming.name}
            onSave={async (name) => {
              await api.PUT("/v1/orgs/{org_id}/projects/{project_id}/labels/{label_id}", {
                params: { path: { ...path, label_id: renaming.id } },
                body: { name },
              });
              await reloadProject(org, project);
              setRenaming(null);
            }}
          />
        )}
      </Dialog>
      <Sure
        title={`Remove ${going?.name}?`}
        button="Remove label"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}/labels/{label_id}", {
            params: { path: { ...path, label_id: going?.id ?? "" } },
          });
          await reloadTasks(org, project);
        }}
      >
        <p>It comes off every task that has it. The tasks themselves stay.</p>
      </Sure>
    </Section>
  );
}

interface RenameProps {
  name: string;
  longest?: number;
  onSave: (name: string) => Promise<void>;
}

function Rename({ name, longest = 50, onSave }: RenameProps) {
  const [typed, setTyped] = useState(name);
  const { busy, problem, run } = useAction();
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void run(() => onSave(typed.trim()));
      }}
    >
      <Field label="Name" value={typed} onChange={setTyped} maxLength={longest} autoFocus />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !typed.trim()}>
        Save
      </Button>
    </form>
  );
}

// --- the end ----------------------------------------------------------------

function Ending({ org, view }: { org: string; view: ProjectView }) {
  const params = { path: { org_id: org, project_id: view.id } };
  const [asking, setAsking] = useState<"archive" | "delete" | null>(null);
  const { busy, problem, run } = useAction();
  const navigate = useNavigate();
  const lists = () => queries.invalidateQueries({ queryKey: ["projects", org] });
  const archived = view.archived_at !== null;
  return (
    <>
      <Section
        title="Export"
        about="A ZIP file with the project as JSON, and its tasks and their history as CSV."
      >
        <div className="row">
          <Button
            tip="Without comments, files, time, or tasks in the trash"
            isDisabled={busy}
            onPress={() =>
              void run(async () =>
                download(
                  await data(
                    api.POST("/v1/orgs/{org_id}/projects/{project_id}/export", {
                      params,
                      parseAs: "blob",
                    }),
                  ),
                  `${view.code}.zip`,
                ),
              )
            }
          >
            Export project
          </Button>
        </div>
      </Section>
      <Section
        title={archived ? "Archived" : "Archive"}
        about={
          archived
            ? "Everyone on the project can still read it. Nobody can change it."
            : "For work that is over. Everyone on the project can still read it, and nobody can change it."
        }
      >
        <div className="row">
          {archived ? (
            <Button
              tip="Everyone on the project can work on it again"
              isDisabled={busy}
              onPress={() =>
                void run(async () => {
                  await api.POST("/v1/orgs/{org_id}/projects/{project_id}/unarchive", { params });
                  await Promise.all([reloadProject(org, view.id), lists()]);
                })
              }
            >
              Take out of the archive
            </Button>
          ) : (
            <Button
              tip="A lead can take it out of the archive again"
              onPress={() => setAsking("archive")}
            >
              Archive project
            </Button>
          )}
        </div>
      </Section>
      <Section title="Delete" about="For something that should not exist.">
        <div className="row">
          <Button
            tip="Closes it to everyone. It can be restored for 30 days"
            onPress={() => setAsking("delete")}
          >
            Delete project
          </Button>
        </div>
      </Section>
      <Problem>{problem}</Problem>
      <Sure
        title={`Archive ${view.name}?`}
        button="Archive"
        isOpen={asking === "archive"}
        onClose={() => setAsking(null)}
        onSure={async () => {
          await api.POST("/v1/orgs/{org_id}/projects/{project_id}/archive", { params });
          await Promise.all([reloadProject(org, view.id), lists()]);
        }}
      >
        <p>It becomes read-only for everyone. A lead can take it out of the archive again.</p>
      </Sure>
      <Sure
        title={`Delete ${view.name}?`}
        button="Delete"
        isOpen={asking === "delete"}
        onClose={() => setAsking(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}", { params });
          await navigate({ to: "/o/$org/projects", params: { org } });
          for (const what of ["project", "tasks"])
            queries.removeQueries({ queryKey: [what, org, view.id] });
          await Promise.all([
            lists(),
            queries.invalidateQueries({ queryKey: ["deleted-projects", org] }),
          ]);
        }}
      >
        <p>
          Nobody can open it any more. For 30 days, its leads and the organization’s administrators
          can restore it from the Projects page. Then it is removed for good.
        </p>
      </Sure>
    </>
  );
}
