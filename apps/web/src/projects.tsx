/** Every project someone may open, and for administrators the ones closed to them. */
import type { ClosedProject, Organization } from "@stratum/api-client";
import { Button, Field, HealthMark, Pick, Tip } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";
import { useAction } from "./action.ts";
import {
  api,
  clientsQuery,
  closedProjectsQuery,
  deletedProjectsQuery,
  membersQuery,
  type ProjectStatus,
  projectListQuery,
  queries,
} from "./data.ts";
import { Empty, Page, Problem, Section, Sure, when } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { nameIn } from "./project.tsx";
import { surely } from "./prove.tsx";

export const STATUSES: Record<ProjectStatus, string> = {
  planned: "Planned",
  active: "Active",
  on_hold: "On hold",
  completed: "Completed",
};
const day = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
export const onDay = (date: string) => <time dateTime={date}>{day.format(new Date(date))}</time>;

export function Projects({ org }: { org: Organization }) {
  const [typed, setTyped] = useState("");
  const [status, setStatus] = useState<ProjectStatus | "any" | "archived">("any");
  const q = useDeferredValue(typed.trim());
  const staff = org.role !== "guest";
  const list = useInfiniteQuery(
    projectListQuery(org.id, {
      ...(q ? { q } : {}),
      ...(status === "any" ? {} : status === "archived" ? { archived: true } : { status }),
    }),
  );
  const { data: clients } = useQuery({ ...clientsQuery(org.id), enabled: staff });
  const { data: members } = useQuery({ ...membersQuery(org.id), enabled: staff });
  if (list.error && !list.data) throw list.error;
  const projects = list.data?.pages.flatMap((p) => p.items);
  const administers = org.role === "owner" || org.role === "administrator";
  const narrowed = q !== "" || status !== "any";
  return (
    <Page title="Projects">
      <div className="filters">
        <Field
          label="Find a project"
          help="Part of a name, or the beginning of a code"
          value={typed}
          onChange={setTyped}
          maxLength={200}
          isSearch
        />
        <Pick
          label="Status"
          help="Archived projects are listed only when you choose Archived"
          value={status}
          choices={[
            { id: "any", text: "Any status" },
            ...Object.entries(STATUSES).map(([id, text]) => ({ id: id as ProjectStatus, text })),
            { id: "archived", text: "Archived" },
          ]}
          onChange={setStatus}
        />
      </div>
      <p className="more">
        <Tip text="Into projects you have, or new ones. You see what would happen before anything is saved">
          <Link to="/o/$org/import" params={{ org: org.id }} className="icon-link">
            <Glyph name="upload" size={16} />
            Import tasks from a spreadsheet
          </Link>
        </Tip>
      </p>
      {!projects && <p role="status">Loading projects</p>}
      {projects?.length === 0 && (
        <Empty
          scene={narrowed ? "nothing-found" : "projects-none"}
          title={narrowed ? "Nothing found" : "No projects yet"}
        >
          <p>
            {narrowed
              ? "No project you can open matches this."
              : "Projects you create or are added to appear here."}
          </p>
        </Empty>
      )}
      {projects && projects.length > 0 && (
        <table className="list projects-list" aria-label="Projects">
          <thead>
            <tr>
              <th scope="col" className="col-code">
                Code
              </th>
              <th scope="col">Project</th>
              <th scope="col">Status</th>
              <th scope="col">Health</th>
              <th scope="col" className="col-from">
                Lead
              </th>
              <th scope="col" className="col-from">
                Due
              </th>
            </tr>
          </thead>
          <tbody>
            {projects.map((p) => {
              const lead = p.lead_id ? nameIn(p.lead_id, members) : null;
              return (
                <tr key={p.id}>
                  <td className="col-code">
                    <span className="code code-chip">{p.code}</span>
                  </td>
                  <th scope="row" className="col-name">
                    <Link to="/o/$org/p/$project" params={{ org: org.id, project: p.id }}>
                      {p.name}
                    </Link>
                    {p.client_id && clients && (
                      <span className="quiet under">
                        {clients.find((c) => c.id === p.client_id)?.name}
                      </span>
                    )}
                  </th>
                  <td className="col-status">{p.archived_at ? "Archived" : STATUSES[p.status]}</td>
                  <td className="col-health">
                    {p.health ? <HealthMark health={p.health} /> : "No update"}
                  </td>
                  <td className="col-from col-lead">
                    {lead ? (
                      <span className="cell-person">
                        <PersonFace id={p.lead_id} name={lead} size={24} />
                        <span>{lead}</span>
                      </span>
                    ) : (
                      "No lead"
                    )}
                  </td>
                  <td className="col-from col-due">{p.due_on && onDay(p.due_on)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {list.hasNextPage && (
        <p className="more">
          <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
            Show more
          </Button>
        </p>
      )}
      <Deleted org={org.id} />
      {administers && <Closed org={org.id} />}
    </Page>
  );
}

function Deleted({ org }: { org: string }) {
  const { data: deleted = [] } = useQuery(deletedProjectsQuery(org));
  const { busy, problem, run } = useAction();
  if (deleted.length === 0) return null;
  return (
    <Section title="Deleted projects" about="Each is removed for good after 30 days.">
      <ul className="lines" aria-label="Deleted projects">
        {deleted.map((p) => (
          <li key={p.id}>
            <div>
              <p className="line-title">
                <span className="code">{p.code}</span> {p.name}
              </p>
              <p className="quiet">Deleted {when(p.deleted_at)}</p>
            </div>
            <Button
              aria-label={`Restore ${p.name}`}
              tip="Everyone who was on it has it back as it was"
              isDisabled={busy}
              onPress={() =>
                void run(async () => {
                  await api.POST("/v1/orgs/{org_id}/projects/{project_id}/restore", {
                    params: { path: { org_id: org, project_id: p.id } },
                  });
                  await Promise.all(
                    ["projects", "deleted-projects", "closed-projects"].map((what) =>
                      queries.invalidateQueries({ queryKey: [what, org] }),
                    ),
                  );
                })
              }
            >
              Restore
            </Button>
          </li>
        ))}
      </ul>
      <Problem>{problem}</Problem>
    </Section>
  );
}

function Closed({ org }: { org: string }) {
  const { data: closed = [] } = useQuery(closedProjectsQuery(org));
  const [taking, setTaking] = useState<ClosedProject | null>(null);
  const navigate = useNavigate();
  if (closed.length === 0) return null;
  const take = async () => {
    const project = taking?.id as string;
    await surely(() =>
      api.POST("/v1/orgs/{org_id}/projects/{project_id}/take-access", {
        params: { path: { org_id: org, project_id: project } },
      }),
    );
    await Promise.all(
      ["projects", "closed-projects"].map((what) =>
        queries.invalidateQueries({ queryKey: [what, org] }),
      ),
    );
    await navigate({ to: "/o/$org/p/$project", params: { org, project } });
  };
  return (
    <Section
      title="For administrators"
      about="Private projects you are not on, and projects that nobody leads. You see their names and leads, and can take access."
    >
      <ul className="lines">
        {closed.map((p) => (
          <li key={p.id}>
            <div>
              <p className="line-title">{p.name}</p>
              <p className="quiet">
                {p.leads.length > 0 ? `Led by ${p.leads.join(", ")}` : "No lead"}
              </p>
            </div>
            <Button
              aria-label={`Take access to ${p.name}`}
              tip="Makes you a lead. The other leads can see it, and it goes on the audit log"
              onPress={() => setTaking(p)}
            >
              Take access
            </Button>
          </li>
        ))}
      </ul>
      <Sure
        title={`Take access to ${taking?.name ?? ""}?`}
        button="Take access"
        isOpen={taking !== null}
        onClose={() => setTaking(null)}
        onSure={take}
      >
        <p>
          You become a lead and can see everything in it. The other leads can see that you did this,
          and it goes on the audit log.
        </p>
      </Sure>
    </Section>
  );
}
