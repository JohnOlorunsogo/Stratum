/** Who is on a project, and in which role. */
import { data, ifMatch, newKey, type ProjectMember, type RoleChange } from "@stratum/api-client";
import { Button, Find, Pick } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useRef, useState } from "react";
import { useAction } from "./action.ts";
import {
  api,
  membersQuery,
  meQuery,
  projectPeopleQuery,
  projectQuery,
  queries,
  teamsQuery,
  useLiveProject,
} from "./data.ts";
import { Problem, Section, Sure, when } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { Loading, ProjectHead } from "./project.tsx";

type StaffRole = RoleChange["role"];
const ROLES: Record<StaffRole, { name: string; may: string }> = {
  lead: { name: "Lead", may: "runs the project and decides who is on it" },
  manager: { name: "Manager", may: "plans, assigns and edits every task" },
  contributor: { name: "Contributor", may: "adds tasks and edits their own" },
  viewer: { name: "Viewer", may: "reads everything, changes nothing" },
};
const CHOICES = (Object.keys(ROLES) as StaffRole[]).map((id) => ({ id, text: ROLES[id].name }));
const nameOfRole = (role: string) => ROLES[role as StaffRole]?.name ?? "Client";

export function ProjectMembers({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const view = useQuery(projectQuery(org, project));
  const on = useQuery(projectPeopleQuery(org, project));
  const navigate = useNavigate();
  const [going, setGoing] = useState<ProjectMember | null>(null);
  const failed = view.error ?? on.error;
  if (failed) throw failed;
  if (!view.data || !on.data) return <Loading />;

  const leads = view.data.actions.includes("can_manage");
  const leaving = going?.principal_id === me.user.id;
  const path = { org_id: org, project_id: project };
  const reload = () => queries.invalidateQueries({ queryKey: ["project", org, project] });
  const remove = async () => {
    await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}/members/{principal_id}", {
      params: { path: { ...path, principal_id: going?.principal_id as string } },
    });
    await queries.invalidateQueries({ queryKey: ["projects", org] });
    if (leaving) await navigate({ to: "/o/$org/projects", params: { org } });
    else await reload();
  };

  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view.data} page="Members" />
      <table className="list people-list" aria-label="Project members">
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Role</th>
            <th scope="col">
              <span className="visually-hidden">Remove</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {on.data.members.map((m) => (
            <tr key={m.principal_id}>
              <th scope="row">
                <div className="member-lead">
                  {m.principal_kind === "team" ? (
                    <span className="member-team-tile" aria-hidden="true">
                      <Glyph name="teams" size={18} />
                    </span>
                  ) : (
                    <PersonFace id={m.principal_id} name={m.name} />
                  )}
                  <div>
                    <span className="title">{m.name}</span>
                    {m.principal_id === me.user.id && " (you)"}
                    {m.principal_kind === "team" && <span className="quiet under">Team</span>}
                    {m.took_access_at && (
                      <span className="quiet under">
                        Administrator who took access, {when(m.took_access_at)}
                      </span>
                    )}
                  </div>
                </div>
              </th>
              <td className="col-role">
                {leads && m.role !== "client" ? (
                  <RoleOf path={path} member={m} onDone={reload} />
                ) : (
                  nameOfRole(m.role)
                )}
              </td>
              <td className="col-end">
                {(leads || m.principal_id === me.user.id) && (
                  <Button
                    kind="quiet"
                    aria-label={m.principal_id === me.user.id ? "Leave" : `Remove ${m.name}`}
                    onPress={() => setGoing(m)}
                  >
                    {m.principal_id === me.user.id ? "Leave" : "Remove"}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {leads && <Add org={org} project={project} here={on.data.members} onDone={reload} />}
      <Section title="What each role may do">
        <ul className="lines">
          {CHOICES.map((r) => (
            <li key={r.id}>
              <p>
                <span className="line-title">{r.text}</span> {ROLES[r.id].may}
              </p>
            </li>
          ))}
        </ul>
      </Section>
      <Sure
        title={leaving ? "Leave this project?" : `Remove ${going?.name ?? ""}?`}
        button={leaving ? "Leave" : "Remove"}
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={remove}
      >
        <p>
          {leaving
            ? "Only a lead can add you again. Tasks you own stay yours until someone takes them."
            : "They lose what this role gave them at once. Tasks they own stay theirs until someone takes them."}
        </p>
      </Sure>
    </section>
  );
}

interface RoleProps {
  path: { org_id: string; project_id: string };
  member: ProjectMember;
  onDone: () => Promise<unknown>;
}

function RoleOf({ path, member, onDone }: RoleProps) {
  const { busy, problem, run } = useAction();
  const change = async (role: StaffRole) => {
    try {
      await api.PATCH("/v1/orgs/{org_id}/projects/{project_id}/members/{principal_id}", {
        params: {
          path: { ...path, principal_id: member.principal_id },
          header: { "if-match": ifMatch(member.version) },
        },
        body: { role },
      });
    } finally {
      await onDone();
    }
  };
  return (
    <div className="bare-label">
      <Pick
        label={`Role of ${member.name}`}
        value={member.role as StaffRole}
        choices={CHOICES}
        onChange={(role) => role !== member.role && void run(() => change(role))}
        isDisabled={busy}
      />
      <Problem>{problem}</Problem>
    </div>
  );
}

interface AddProps {
  org: string;
  project: string;
  here: ProjectMember[];
  onDone: () => Promise<unknown>;
}

function Add({ org, project, here, onDone }: AddProps) {
  const { data: members = [] } = useQuery(membersQuery(org));
  const { data: teams = [] } = useQuery(teamsQuery(org));
  const [who, setWho] = useState<string | null>(null);
  const [role, setRole] = useState<StaffRole>("contributor");
  // The field keeps its own text, so a fresh one is the way to empty it
  const [round, setRound] = useState(0);
  const { busy, problem, run } = useAction();
  const attempt = useRef({ what: "", key: "" });
  const taken = new Set(here.map((m) => m.principal_id));
  const choices = [
    ...teams.map((t) => ({ id: t.id, text: `${t.name} (team)` })),
    ...members.map((m) => ({ id: m.user_id, text: m.name })),
  ].filter((c) => !taken.has(c.id));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!who) return;
    void run(async () => {
      const kind = teams.some((t) => t.id === who) ? "team" : "user";
      const what = `${who} ${role}`;
      if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
      await data(
        api.POST("/v1/orgs/{org_id}/projects/{project_id}/members", {
          params: {
            path: { org_id: org, project_id: project },
            header: { "idempotency-key": attempt.current.key },
          },
          body: { kind, id: who, role },
        }),
      );
      attempt.current = { what: "", key: "" };
      setWho(null);
      setRound(round + 1);
      await onDone();
    });
  };
  return (
    <Section title="Add someone" about="A person, or a whole team in one role.">
      <form onSubmit={submit} className="stack">
        <div className="pair">
          <Find
            key={round}
            label="Person or team"
            help="A team counts as one: whoever joins or leaves it gains or loses the role with it"
            value={who}
            choices={choices}
            onChange={setWho}
          />
          <Pick label="Role" value={role} choices={CHOICES} onChange={setRole} />
        </div>
        <Problem>{problem}</Problem>
        <Button
          type="submit"
          kind="primary"
          tip="They can open the project at once. Stratum does not write to them about it"
          isDisabled={busy || !who}
        >
          Add to project
        </Button>
      </form>
    </Section>
  );
}
