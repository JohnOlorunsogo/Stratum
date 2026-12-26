/** Every project someone may open, and for administrators the ones closed to them. */
import type { ClosedProject, Organization } from "@stratum/api-client";
import { Button, Field, HealthMark, Pick } from "@stratum/ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";
import {
  api,
  clientsQuery,
  closedProjectsQuery,
  membersQuery,
  type ProjectStatus,
  projectListQuery,
  queries,
} from "./data.ts";
import { Page, Section, Sure } from "./parts.tsx";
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
  const [status, setStatus] = useState<ProjectStatus | "any">("any");
  const q = useDeferredValue(typed.trim());
  const staff = org.role !== "guest";
  const list = useInfiniteQuery(
    projectListQuery(org.id, { ...(q ? { q } : {}), ...(status === "any" ? {} : { status }) }),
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
        <Field label="Find a project" value={typed} onChange={setTyped} maxLength={200} />
        <Pick
          label="Status"
          value={status}
          choices={[
            { id: "any", text: "Any status" },
            ...Object.entries(STATUSES).map(([id, text]) => ({ id: id as ProjectStatus, text })),
          ]}
          onChange={setStatus}
        />
      </div>
      {!projects && <p role="status">Loading projects</p>}
      {projects?.length === 0 && (
        <div className="empty">
          <h2>{narrowed ? "Nothing found" : "No projects yet"}</h2>
          <p>
            {narrowed
              ? "No project you can open matches this."
              : "Projects you create or are added to appear here."}
          </p>
        </div>
      )}
      {projects && projects.length > 0 && (
        <table className="list" aria-label="Projects">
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
            {projects.map((p) => (
              <tr key={p.id}>
                <td className="col-code code">{p.code}</td>
                <th scope="row">
                  <Link to="/o/$org/p/$project" params={{ org: org.id, project: p.id }}>
                    {p.name}
                  </Link>
                  {p.client_id && clients && (
                    <span className="quiet under">
                      {clients.find((c) => c.id === p.client_id)?.name}
                    </span>
                  )}
                </th>
                <td>{STATUSES[p.status]}</td>
                <td>{p.health ? <HealthMark health={p.health} /> : "No update"}</td>
                <td className="col-from">{p.lead_id ? nameIn(p.lead_id, members) : "No lead"}</td>
                <td className="col-from">{p.due_on && onDay(p.due_on)}</td>
              </tr>
            ))}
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
      {administers && <Closed org={org.id} />}
    </Page>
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
      title="Private projects you are not on"
      about="As an administrator you see their names and leads, and nothing inside them."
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
            <Button aria-label={`Take access to ${p.name}`} onPress={() => setTaking(p)}>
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
