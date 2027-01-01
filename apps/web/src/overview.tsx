/** What a project is about, and how it is going. */
import {
  data,
  ifMatch,
  newKey,
  type ProjectChange,
  type ProjectView,
  type Update,
} from "@stratum/api-client";
import { Clash, merge } from "@stratum/shared/merge";
import {
  Area,
  Button,
  DateInput,
  Field,
  Find,
  HealthMark,
  healthName,
  Notice,
  Pick,
} from "@stratum/ui";
import {
  infiniteQueryOptions,
  useInfiniteQuery,
  useQuery,
  useSuspenseQuery,
} from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useAction } from "./action.ts";
import {
  alsoForget,
  api,
  clientsQuery,
  membersQuery,
  meQuery,
  type ProjectStatus,
  projectPeopleQuery,
  projectQuery,
  queries,
  useLiveProject,
} from "./data.ts";
import { type Begun, forgetStatuses, keepStatus, readStatus } from "./kept-status.ts";
import { Problem, Section, when } from "./parts.tsx";
import { Loading, nameIn, ProjectHead } from "./project.tsx";
import { onDay, STATUSES } from "./projects.tsx";
import { StatusDraft } from "./status-draft.tsx";
import { Summary, summaryQuery } from "./summary.tsx";
import { Again } from "./templates.tsx";

export function Overview({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const here = me.organizations.find((o) => o.id === org);
  const staff = here?.role !== "guest";
  const view = useQuery(projectQuery(org, project));
  const { data: on, error: peopleFailed } = useQuery(projectPeopleQuery(org, project));
  const updates = useInfiniteQuery(updatesQuery(org, project));
  const summary = useQuery(summaryQuery(org, project));
  const { data: members } = useQuery({ ...membersQuery(org), enabled: staff });
  const failed = view.error ?? peopleFailed;
  if (failed) throw failed;
  // All of it at once: a part that comes later would move what someone is already using
  if (!view.data || !on || updates.isPending || summary.isPending) return <Loading />;
  const leads = view.data.actions.includes("can_manage");
  const nameOf = (id: string) => nameIn(id, on.people, members);
  const heads = on.members
    .filter((m) => m.role === "lead" && m.principal_kind === "user")
    .map((m) => ({ id: m.principal_id, text: m.name }));

  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view.data} page="Overview" />
      <Summary org={org} view={view.data} nameOf={nameOf} />
      <Updates
        org={org}
        project={project}
        me={me.user.id}
        leads={leads}
        ai={here?.ai ?? false}
        nameOf={nameOf}
      />
      <Section
        title="Details"
        about={
          leads ? "Everyone on the project sees these." : "The project’s leads can change these."
        }
      >
        {leads ? (
          <Details org={org} view={view.data} heads={heads} />
        ) : (
          <Facts org={org} view={view.data} staff={staff} nameOf={nameOf} />
        )}
      </Section>
      {here && <Again org={here} view={view.data} />}
    </section>
  );
}

// --- how it is going ----------------------------------------------------------

interface UpdatesProps {
  org: string;
  project: string;
  me: string;
  leads: boolean;
  /** Whether a draft can be asked for. If not, nothing here says so. */
  ai: boolean;
  nameOf: (id: string) => string;
}

const updatesQuery = (org_id: string, project_id: string) =>
  infiniteQueryOptions({
    // Starts with the project's key, so live changes to the project reload it
    queryKey: ["project", org_id, project_id, "updates"],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/projects/{project_id}/updates", {
          params: {
            path: { org_id, project_id },
            query: { limit: 5, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });

function Updates({ org, project, me, leads, ai, nameOf }: UpdatesProps) {
  const path = { org_id: org, project_id: project };
  const list = useInfiniteQuery(updatesQuery(org, project));
  const updates = list.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <Section
      title="How it is going"
      about={leads ? "What you post stays as it is. Post again when things change." : null}
    >
      {leads && <Post path={path} me={me} ai={ai} />}
      {list.isSuccess && updates.length === 0 && <p>No update yet.</p>}
      {updates.length > 0 && (
        <ol className="updates" aria-label="Status updates">
          {updates.map((u) => (
            <Said key={u.id} update={u} by={nameOf(u.author_id)} />
          ))}
        </ol>
      )}
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
    </Section>
  );
}

function Said({ update, by }: { update: Update; by: string }) {
  return (
    <li>
      <p>
        <HealthMark health={update.health} />
      </p>
      <p className="said">{update.reason}</p>
      <p className="quiet">
        {by}, {when(update.at)}
        {update.drafted_with_ai && ". Drafted with AI"}
      </p>
    </li>
  );
}

/** What the API takes. */
const LONGEST = 2000;

alsoForget.add(forgetStatuses);

interface PostProps {
  path: { org_id: string; project_id: string };
  me: string;
  ai: boolean;
}

function Post({ path, me, ai }: PostProps) {
  const of = `${me} ${path.project_id}`;
  const [{ health, reason, drafted }, setBegun] = useState(() => readStatus(of));
  // An answer may come after they typed on, or left the page. So from what is there by then
  const change = (edit: (was: Begun) => Partial<Begun>) => {
    const was = readStatus(of);
    const now = { ...was, ...edit(was) };
    keepStatus(of, now);
    setBegun(now);
  };
  const form = useRef<HTMLFormElement>(null);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const body = { health, reason: reason.trim(), ai_run_id: drafted };
      const what = JSON.stringify(body);
      if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
      await api.POST("/v1/orgs/{org_id}/projects/{project_id}/updates", {
        params: { path, header: { "idempotency-key": attempt.current.key } },
        body,
      });
      attempt.current = { what: "", key: "" };
      // What they wrote meanwhile stays
      change((was) => (was.reason === reason ? { reason: "", drafted: null } : {}));
      await reload(path.org_id, path.project_id);
    });
  };
  const write = (text: string) =>
    // Whoever empties it begins with words of their own
    change(() => ({ reason: text, ...(text.trim() ? {} : { drafted: null }) }));
  const use = (text: string, run: string) =>
    // Below what they wrote already
    change((was) => ({
      reason: [was.reason.trim(), text].filter(Boolean).join("\n\n"),
      drafted: run,
    }));
  const show = () => {
    const field = form.current?.querySelector("textarea");
    field?.focus({ preventScroll: true });
    field?.scrollIntoView({ block: "center" });
  };
  const tooLong = reason.trim().length > LONGEST;
  const choices = (["on_track", "at_risk", "off_track"] as const).map((h) => ({
    id: h,
    text: healthName(h),
    content: <HealthMark health={h} />,
  }));
  return (
    <form onSubmit={submit} className="stack" ref={form}>
      <Pick
        label="The project is"
        help="Shown as its health in the list of projects, until you post the next update"
        value={health}
        choices={choices}
        onChange={(to) => change(() => ({ health: to }))}
      />
      <Draft org={path.org_id} project={path.project_id} ai={ai} onUse={use} onUsed={show} />
      <Area
        label="Why"
        value={reason}
        onChange={write}
        maxLength={LONGEST}
        rows={drafted ? 8 : 3}
        isRequired
        {...(drafted
          ? {
              hint: "What does this leave out? AI knows only what is in Stratum, not what was said on the phone. Readers will see that it was drafted with AI.",
            }
          : {})}
      />
      {tooLong && (
        <Notice tone="problem">
          <p>This is longer than {LONGEST} characters. Shorten it to post it.</p>
        </Notice>
      )}
      <Problem>{problem}</Problem>
      <Button
        type="submit"
        kind="primary"
        tip="Everyone who can open the project reads it. The client does not"
        isDisabled={busy || !reason.trim() || tooLong}
      >
        Post update
      </Button>
    </form>
  );
}

interface DraftProps {
  org: string;
  project: string;
  ai: boolean;
  onUse: (text: string, run: string) => void;
  onUsed: () => void;
}

/** Nothing at all without AI, unless it took a draft along that someone was looking at. */
function Draft({ ai, ...rest }: DraftProps) {
  const [has, setHas] = useState(false);
  const words = useRef<HTMLDivElement>(null);
  const lost = has && !ai;
  useEffect(() => {
    // The button they pressed is gone. Whoever types on is left alone
    if (lost && document.activeElement === document.body) words.current?.focus();
  }, [lost]);
  if (ai) return <StatusDraft {...rest} onHas={setHas} />;
  return (
    lost && (
      <div className="draft" ref={words} tabIndex={-1}>
        <Notice>
          <p>AI is no longer available here, so the draft cannot be used. What you wrote stays.</p>
        </Notice>
      </div>
    )
  );
}

const reload = (org: string, project: string) =>
  Promise.all([
    queries.invalidateQueries({ queryKey: ["project", org, project] }),
    queries.invalidateQueries({ queryKey: ["projects", org] }),
  ]);

// --- details ------------------------------------------------------------------

const VISIBLE = {
  private: "Only people added to it",
  organization: "Everyone in the organization",
} as const;

interface FactsProps {
  org: string;
  view: ProjectView;
  staff: boolean;
  nameOf: (id: string) => string;
}

function Facts({ org, view, staff, nameOf }: FactsProps) {
  const { data: clients } = useQuery({ ...clientsQuery(org), enabled: staff });
  const client = clients?.find((c) => c.id === view.client_id);
  return (
    <>
      {view.description && <p className="said">{view.description}</p>}
      <dl className="record">
        <dt>Status</dt>
        <dd>{STATUSES[view.status]}</dd>
        {client && (
          <>
            <dt>Client</dt>
            <dd>
              <Link to="/o/$org/clients/$client" params={{ org, client: client.id }}>
                {client.name}
              </Link>
            </dd>
          </>
        )}
        <dt>Lead</dt>
        <dd>{view.lead_id ? nameOf(view.lead_id) : "Nobody"}</dd>
        <dt>Start</dt>
        <dd>{view.start_on ? onDay(view.start_on) : "Not set"}</dd>
        <dt>Due</dt>
        <dd>{view.due_on ? onDay(view.due_on) : "Not set"}</dd>
        <dt>Visible to</dt>
        <dd>{VISIBLE[view.visibility]}</dd>
      </dl>
    </>
  );
}

const LABELS: Record<keyof ProjectChange, string> = {
  name: "name",
  client_id: "client",
  lead_id: "lead",
  start_on: "start date",
  due_on: "due date",
  status: "status",
  visibility: "visibility",
  description: "description",
  calendar_id: "working days",
};

interface DetailsProps {
  org: string;
  view: ProjectView;
  heads: { id: string; text: string }[];
}

function Details({ org, view, heads }: DetailsProps) {
  const { data: clients = [] } = useQuery(clientsQuery(org));
  // Only what was touched, so everything else keeps following other people's changes
  const [draft, setDraft] = useState<ProjectChange>({});
  // The project as it was when the first field was touched
  const base = useRef<ProjectView | null>(null);
  const [clash, setClash] = useState<ProjectView | null>(null);
  const [saved, setSaved] = useState(false);
  const { busy, problem, run } = useAction();
  const now = { ...view, ...draft };
  const set = (change: ProjectChange) => {
    base.current ??= view;
    setSaved(false);
    setDraft({ ...draft, ...change });
  };
  const start = () => {
    base.current = null;
    setDraft({});
    setClash(null);
  };

  const save = (from: ProjectView) =>
    void run(async () => {
      setClash(null);
      const send = (version: number) =>
        data(
          api.PATCH("/v1/orgs/{org_id}/projects/{project_id}", {
            params: {
              path: { org_id: org, project_id: view.id },
              header: { "if-match": ifMatch(version) },
            },
            body: draft,
          }),
        );
      try {
        await merge(from, draft, send);
      } catch (e) {
        if (!(e instanceof Clash)) throw e;
        await reload(org, view.id);
        setClash(e.current as ProjectView);
        return;
      }
      await reload(org, view.id);
      start();
      setSaved(true);
    });

  const taken =
    clash &&
    (Object.keys(draft) as (keyof ProjectChange)[])
      .filter((f) => clash[f] !== base.current?.[f] && clash[f] !== draft[f])
      .map((f) => LABELS[f]);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (base.current) save(base.current);
      }}
    >
      <Field
        label="Name"
        value={now.name ?? ""}
        onChange={(name) => set({ name })}
        maxLength={200}
        isRequired
      />
      <Area
        label="Description"
        value={now.description ?? ""}
        onChange={(description) => set({ description })}
        maxLength={5000}
      />
      <div className="pair">
        <Pick
          label="Status"
          help="Setting it to Active keeps the plan as it is now to compare with, if none is kept yet"
          value={now.status}
          choices={Object.entries(STATUSES).map(([id, text]) => ({
            id: id as ProjectStatus,
            text,
          }))}
          onChange={(status) => set({ status })}
        />
        <Pick
          label="Lead"
          help="The one named for the project. Only people with the Lead role are listed"
          value={now.lead_id ?? null}
          choices={heads}
          onChange={(lead_id) => set({ lead_id })}
        />
      </div>
      <Find
        label="Client"
        help="This alone shows them nothing. You invite them from the project’s Client tab"
        hint="Empty for your own work"
        value={now.client_id ?? null}
        choices={clients.map((c) => ({ id: c.id, text: c.name }))}
        onChange={(client_id) => client_id !== (now.client_id ?? null) && set({ client_id })}
      />
      <div className="pair">
        <DateInput
          label="Start"
          help="Start and due are of the project as a whole. No task moves with them"
          value={now.start_on ?? null}
          onChange={(start_on) => set({ start_on })}
        />
        <DateInput label="Due" value={now.due_on ?? null} onChange={(due_on) => set({ due_on })} />
      </div>
      <Pick
        label="Who can see it"
        help="Everyone means all members, who can then read it. Only people added to it can change it"
        value={now.visibility}
        choices={Object.entries(VISIBLE).map(([id, text]) => ({
          id: id as keyof typeof VISIBLE,
          text,
        }))}
        onChange={(visibility) => set({ visibility })}
      />
      <Problem>{problem}</Problem>
      {clash && (
        <Notice tone="problem">
          <p>
            <strong>Someone changed this first.</strong> They changed the {taken?.join(" and the ")}
            . Nothing of yours is saved yet.
          </p>
          <div className="row">
            <Button tip="Saves yours over theirs" onPress={() => save(clash)}>
              Use mine
            </Button>
            <Button kind="quiet" tip="Drops everything you changed here" onPress={start}>
              Keep theirs
            </Button>
          </div>
        </Notice>
      )}
      {saved && (
        <Notice>
          <p>Saved</p>
        </Notice>
      )}
      <Button
        type="submit"
        kind="primary"
        isDisabled={busy || clash !== null || Object.keys(draft).length === 0 || !now.name?.trim()}
      >
        Save details
      </Button>
    </form>
  );
}
