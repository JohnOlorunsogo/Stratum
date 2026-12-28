/** Templates: projects that can be started again, and how one becomes another version. */
import {
  data,
  ifMatch,
  newKey,
  type Organization,
  type Outline,
  type ProjectOutline,
  type ProjectView,
  type Template,
} from "@stratum/api-client";
import { Area, Button, Dialog, Field, Pick } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { api, membersQuery, meQuery, queries } from "./data.ts";
import { Empty, Page, Problem, Section, Sure, when } from "./parts.tsx";
import { nameIn } from "./project.tsx";

export const templatesQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["templates", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/templates", { params: { path: { org_id } } })),
  });

/** Goes before the key of one, where templates of the organization have their id. */
export const STARTER = "starter:";

/** Plans that come with Stratum. They change only when it does. */
export const startersQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["starters", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/starters", { params: { path: { org_id } } })),
    staleTime: Number.POSITIVE_INFINITY,
  });

export const templateQuery = (org_id: string, template_id: string) =>
  queryOptions({
    queryKey: ["templates", org_id, template_id],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/templates/{template_id}", {
          params: { path: { org_id, template_id } },
        }),
      ),
  });

/** What a project would become, as a copy or as a template. */
export const outlineQuery = (org_id: string, project_id: string) =>
  queryOptions({
    // Starts with the project's key, so changes to the project reload it
    queryKey: ["project", org_id, project_id, "outline"],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/outline", {
          params: { path: { org_id, project_id } },
        }),
      ),
  });

const reload = (org: string) => queries.invalidateQueries({ queryKey: ["templates", org] });
const count = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;

export function sayOutline(o: Outline): string {
  const days = o.days ? ` over ${count(o.days, "working day")}` : "";
  return `${count(o.tasks, "task")}${days}, ${count(o.roles.length, "role")}`;
}

/** "start with a plan for a new website, a brand identity or ..." */
function Starters({ org }: { org: string }) {
  const { data: starters = [] } = useQuery(startersQuery(org));
  return (
    <>
      start with one that comes with Stratum:{" "}
      {starters.map((s, i) => (
        <span key={s.key}>
          {i > 0 && (i === starters.length - 1 ? " or " : ", ")}
          <Link to="/o/$org/new-project" params={{ org }} search={{ template: STARTER + s.key }}>
            {s.name}
          </Link>
        </span>
      ))}
      .
    </>
  );
}

export function Templates({ org }: { org: Organization }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const { data: list, error } = useQuery(templatesQuery(org.id));
  const { data: members } = useQuery(membersQuery(org.id));
  const [editing, setEditing] = useState<Template | null>(null);
  const [reading, setReading] = useState<Template | null>(null);
  const [going, setGoing] = useState<Template | null>(null);
  if (error) throw error;
  const administers = org.role === "owner" || org.role === "administrator";
  const creates = administers || org.members_create_projects === true;
  return (
    <Page title="Templates">
      {!list && <p role="status">Loading templates</p>}
      {list?.length === 0 && (
        <Empty scene="templates-none" title="No templates yet">
          <p>Open a project that went well, then its overview, and save it as a template.</p>
          {creates && (
            <p>
              Until then, <Starters org={org.id} />
            </p>
          )}
        </Empty>
      )}
      {list && list.length > 0 && (
        <>
          <p className="more">
            To change one, start a project from it, change that, and save it as the next version.
            Projects made before stay as they are.
          </p>
          <div className="lines-pane">
            <ul className="lines" aria-label="Templates">
              {list.map((t) => (
                <li key={t.id}>
                  <div className="member-lead">
                    <span className="member-team-tile" aria-hidden="true">
                      <Glyph name="templates" size={18} />
                    </span>
                    <div>
                      <p className="line-title">{t.name}</p>
                      {t.description && <p className="said">{t.description}</p>}
                      <p className="quiet">
                        Version {t.newest.number}: {sayOutline(t.newest.outline)}
                      </p>
                    </div>
                  </div>
                  <div className="row">
                    {creates && (
                      <Link
                        to="/o/$org/new-project"
                        params={{ org: org.id }}
                        search={{ template: t.id }}
                        aria-label={`Start a project from ${t.name}`}
                      >
                        Start a project
                      </Link>
                    )}
                    <Button
                      kind="quiet"
                      aria-label={`Versions of ${t.name}`}
                      onPress={() => setReading(t)}
                    >
                      Versions
                    </Button>
                    {(administers || t.created_by === me.user.id) && (
                      <>
                        <Button
                          kind="quiet"
                          aria-label={`Rename ${t.name}`}
                          onPress={() => setEditing(t)}
                        >
                          Rename
                        </Button>
                        <Button
                          kind="quiet"
                          aria-label={`Remove ${t.name}`}
                          onPress={() => setGoing(t)}
                        >
                          Remove
                        </Button>
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
      <Dialog
        title={`Versions of ${reading?.name}`}
        isOpen={reading !== null}
        onClose={() => setReading(null)}
      >
        {reading && (
          <Versions
            org={org.id}
            template={reading}
            creates={creates}
            nameOf={(id) => nameIn(id, members)}
          />
        )}
      </Dialog>
      <Dialog title="Rename template" isOpen={editing !== null} onClose={() => setEditing(null)}>
        {editing && <Rename org={org.id} template={editing} onDone={() => setEditing(null)} />}
      </Dialog>
      <Sure
        title={`Remove ${going?.name}?`}
        button="Remove template"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/templates/{template_id}", {
            params: { path: { org_id: org.id, template_id: going?.id ?? "" } },
          });
          await reload(org.id);
        }}
      >
        <p>
          All its versions go, and cannot come back. Projects that were made from it stay as they
          are.
        </p>
      </Sure>
    </Page>
  );
}

interface VersionsProps {
  org: string;
  template: Template;
  creates: boolean;
  nameOf: (id: string) => string;
}

function Versions({ org, template, creates, nameOf }: VersionsProps) {
  const { data: detail } = useQuery(templateQuery(org, template.id));
  if (!detail) return <p role="status">Loading versions</p>;
  return (
    <ul className="lines" aria-label="Versions">
      {detail.versions.map((v) => (
        <li key={v.id}>
          <div>
            <p className="line-title">Version {v.number}</p>
            <p>{sayOutline(v.outline)}</p>
            {v.outline.roles.length > 0 && (
              <p className="quiet">{v.outline.roles.map((r) => r.name).join(", ")}</p>
            )}
            <p className="quiet">
              {nameOf(v.created_by)}, {when(v.created_at)}
            </p>
          </div>
          {creates && (
            <Link
              to="/o/$org/new-project"
              params={{ org }}
              search={{ template: template.id, version: v.id }}
              aria-label={`Start a project from version ${v.number}`}
            >
              Start a project
            </Link>
          )}
        </li>
      ))}
    </ul>
  );
}

function Rename({
  org,
  template,
  onDone,
}: {
  org: string;
  template: Template;
  onDone: () => void;
}) {
  const [name, setName] = useState(template.name);
  const [description, setDescription] = useState(template.description);
  const { busy, problem, run } = useAction();
  const against = useVersion(template.version);
  const save = () =>
    run(async () => {
      await against((version) =>
        api.PUT("/v1/orgs/{org_id}/templates/{template_id}", {
          params: {
            path: { org_id: org, template_id: template.id },
            header: { "if-match": ifMatch(version) },
          },
          body: { name: name.trim(), description: description.trim() },
        }),
      );
      await reload(org);
      onDone();
    });
  return (
    <div className="stack">
      <Field label="Name" value={name} onChange={setName} maxLength={200} autoFocus />
      <Area label="What it is for" value={description} onChange={setDescription} maxLength={5000} />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button kind="primary" isDisabled={busy || !name.trim()} onPress={() => void save()}>
          Save
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

// --- on the page of a project ---------------------------------------------------

/** Doing the project once more: as a copy, or as a template for everyone. */
export function Again({ org, view }: { org: Organization; view: ProjectView }) {
  const [saving, setSaving] = useState(false);
  const { data: outline } = useQuery(outlineQuery(org.id, view.id));
  const administers = org.role === "owner" || org.role === "administrator";
  const creates = administers || (org.role === "member" && org.members_create_projects);
  const leads = view.actions.includes("can_manage") && org.role !== "guest";
  if (!creates && !leads) return null;
  const made = outline?.made_from;
  return (
    <Section title="Do it again" about="With the same tasks, dependencies and spacing in time.">
      {made && (
        <p>
          Made from {made.name}, version {made.number}.
          {made.newest_number > made.number && ` The newest is ${made.newest_number}.`}
        </p>
      )}
      <div className="row">
        {creates && (
          <Link to="/o/$org/new-project" params={{ org: org.id }} search={{ copy: view.id }}>
            Copy this project
          </Link>
        )}
        {leads && (
          <Button isDisabled={!outline} onPress={() => setSaving(true)}>
            Save as template
          </Button>
        )}
      </div>
      <Dialog title="Save as template" isOpen={saving} onClose={() => setSaving(false)}>
        {outline && (
          <SaveTemplate org={org} view={view} outline={outline} onClose={() => setSaving(false)} />
        )}
      </Dialog>
    </Section>
  );
}

interface SaveProps {
  org: Organization;
  view: ProjectView;
  outline: ProjectOutline;
  onClose: () => void;
}

function SaveTemplate({ org, view, outline, onClose }: SaveProps) {
  const navigate = useNavigate();
  const { data: me } = useSuspenseQuery(meQuery);
  const { data: members } = useQuery(membersQuery(org.id));
  const { data: templates = [] } = useQuery(templatesQuery(org.id));
  const administers = org.role === "owner" || org.role === "administrator";
  const source = templates.find((t) => t.id === outline.made_from?.template_id);
  const next = source && (administers || source.created_by === me.user.id) ? source : null;
  const [as, setAs] = useState<"new" | "next" | null>(null);
  const kind = as ?? (next ? "next" : "new");
  const [name, setName] = useState(view.name);
  const [description, setDescription] = useState("");
  const [roles, setRoles] = useState<Record<string, string>>({});
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const nameOf = (r: Outline["roles"][number]) => roles[r.key] ?? r.name ?? "";
  const named = outline.roles.map((r) => ({ key: r.key, name: nameOf(r).trim() }));

  const save = () =>
    run(async () => {
      const body = { project_id: view.id, roles: named };
      const what = JSON.stringify([kind, name, description, body]);
      if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
      const header = { "idempotency-key": attempt.current.key };
      try {
        if (kind === "next" && next) {
          await api.POST("/v1/orgs/{org_id}/templates/{template_id}/versions", {
            params: { path: { org_id: org.id, template_id: next.id }, header },
            body,
          });
        } else {
          await api.POST("/v1/orgs/{org_id}/templates", {
            params: { path: { org_id: org.id }, header },
            body: { ...body, name: name.trim(), description: description.trim() },
          });
        }
      } catch (e) {
        // Someone may have changed who does what meanwhile
        await queries.invalidateQueries({ queryKey: outlineQuery(org.id, view.id).queryKey });
        throw e;
      }
      await reload(org.id);
      await navigate({ to: "/o/$org/templates", params: { org: org.id } });
    });

  // Whose role it is has to be known before anyone can name it
  if (!members) return <p role="status">Loading who does what</p>;
  return (
    <div className="stack">
      <p>
        {sayOutline(outline)}. Everyone in the organization except guests can read it and start
        projects from it, even if this project is private.
      </p>
      {next && (
        <Pick
          label="Save it as"
          value={kind}
          choices={[
            { id: "next", text: `Version ${next.newest.number + 1} of ${next.name}` },
            { id: "new", text: "A new template" },
          ]}
          onChange={setAs}
        />
      )}
      {kind === "new" && (
        <>
          <Field label="Template name" value={name} onChange={setName} maxLength={200} autoFocus />
          <Area
            label="What it is for"
            value={description}
            onChange={setDescription}
            maxLength={5000}
          />
        </>
      )}
      {outline.roles.length > 0 && (
        <fieldset className="checks">
          <legend>Roles instead of names</legend>
          {outline.roles.map((r) => (
            <Field
              key={r.key}
              label={
                r.name
                  ? `${r.name}, ${count(r.tasks, "task")}`
                  : `Role of ${nameIn(r.user_id ?? "", members)}, ${count(r.tasks, "task")}`
              }
              value={nameOf(r)}
              onChange={(v) => setRoles((now) => ({ ...now, [r.key]: v }))}
              maxLength={100}
            />
          ))}
          <p className="quiet">Like Designer or Developer. Two with the same name become one.</p>
        </fieldset>
      )}
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          kind="primary"
          isDisabled={busy || named.some((r) => !r.name) || (kind === "new" && !name.trim())}
          onPress={() => void save()}
        >
          Save template
        </Button>
        <Button kind="quiet" onPress={onClose}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
