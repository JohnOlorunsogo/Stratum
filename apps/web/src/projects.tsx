/** Every project someone may open, and for administrators the ones closed to them. */
import type { ClosedProject, Organization } from "@stratum/api-client";
import { Button } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { api, closedProjectsQuery, projectsQuery, queries } from "./data.ts";
import { Page, Section, Sure } from "./parts.tsx";
import { surely } from "./prove.tsx";

export function Projects({ org }: { org: Organization }) {
  const { data: projects } = useSuspenseQuery(projectsQuery(org.id));
  const administers = org.role === "owner" || org.role === "administrator";
  return (
    <Page title="Projects">
      {projects.length === 0 ? (
        <div className="empty">
          <h2>No projects yet</h2>
          <p>Projects you create or are added to appear here.</p>
        </div>
      ) : (
        <table className="list" aria-label="Projects">
          <thead>
            <tr>
              <th scope="col" className="col-code">
                Code
              </th>
              <th scope="col">Project</th>
              <th scope="col">Open to</th>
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
                </th>
                <td>{p.visibility === "private" ? "People on it" : "Everyone"}</td>
              </tr>
            ))}
          </tbody>
        </table>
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
