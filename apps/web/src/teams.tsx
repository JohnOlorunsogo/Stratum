/** Teams: people who can be put on a project as one. */
import { data, ifMatch, newKey, type Organization, type Team } from "@stratum/api-client";
import { Button, Dialog, Field, Pick, PickMany } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useAction } from "./action.ts";
import { api, membersQuery, queries, teamsQuery } from "./data.ts";
import { Empty, Page, Problem, Sure } from "./parts.tsx";

export function Teams({ org }: { org: Organization }) {
  const teams = useQuery(teamsQuery(org.id));
  const { data: members = [] } = useQuery(membersQuery(org.id));
  // A team, or "new" while one is being made
  const [open, setOpen] = useState<Team | "new" | null>(null);
  const [going, setGoing] = useState<Team | null>(null);
  if (teams.error && !teams.data) throw teams.error;
  const administers = org.role === "owner" || org.role === "administrator";
  const nameOf = (id: string) => members.find((m) => m.user_id === id)?.name ?? "Someone";
  const reload = () => queries.invalidateQueries({ queryKey: ["teams", org.id] });

  return (
    <Page title="Teams">
      {!teams.data && <p role="status">Loading teams</p>}
      {teams.data?.length === 0 && (
        <Empty scene="teams-none" title="No teams yet">
          <p>
            {administers
              ? "Group people who work together, then add them to a project in one step."
              : "An administrator can group people who work together."}
          </p>
        </Empty>
      )}
      {teams.data && teams.data.length > 0 && (
        <table className="list teams-list" aria-label="Teams">
          <thead>
            <tr>
              <th scope="col">Team</th>
              <th scope="col">Lead</th>
              {administers && (
                <th scope="col">
                  <span className="visually-hidden">Change</span>
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {teams.data.map((t) => (
              <tr key={t.id}>
                <th scope="row">
                  <div className="member-lead">
                    <span className="member-team-tile" aria-hidden="true">
                      <Glyph name="teams" size={18} />
                    </span>
                    <div>
                      <span className="title">{t.name}</span>
                      <span className="quiet under">
                        {t.member_ids.map(nameOf).sort().join(", ") || "Nobody yet"}
                      </span>
                    </div>
                  </div>
                </th>
                <td>{t.lead_id ? nameOf(t.lead_id) : "None"}</td>
                {administers && (
                  <td className="col-end">
                    <div className="row row-tight">
                      <Button
                        kind="quiet"
                        aria-label={`Change ${t.name}`}
                        onPress={() => setOpen(t)}
                      >
                        Change
                      </Button>
                      <Button
                        kind="quiet"
                        aria-label={`Remove ${t.name}`}
                        onPress={() => setGoing(t)}
                      >
                        Remove
                      </Button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {administers && (
        <Button
          tip="Can be added to a project as a whole, in one role"
          onPress={() => setOpen("new")}
        >
          New team
        </Button>
      )}
      <Dialog
        title={open === "new" ? "New team" : (open?.name ?? "")}
        isOpen={open !== null}
        onClose={() => setOpen(null)}
      >
        {open && (
          <Edit
            org={org.id}
            team={open === "new" ? null : open}
            people={members.filter((m) => m.role !== "guest")}
            onDone={() => setOpen(null)}
          />
        )}
      </Dialog>
      <Sure
        title={`Remove ${going?.name ?? ""}?`}
        button="Remove team"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/teams/{team_id}", {
            params: { path: { org_id: org.id, team_id: going?.id as string } },
          });
          await reload();
        }}
      >
        <p>
          Its people stay in the organization, but lose every project they were on only through this
          team. This cannot be undone.
        </p>
      </Sure>
    </Page>
  );
}

const NOBODY = "nobody";

interface EditProps {
  org: string;
  team: Team | null;
  people: { user_id: string; name: string }[];
  onDone: () => void;
}

function Edit({ org, team, people, onDone }: EditProps) {
  const [name, setName] = useState(team?.name ?? "");
  const [members, setMembers] = useState(team?.member_ids ?? []);
  const [lead, setLead] = useState(team?.lead_id ?? NOBODY);
  const [key] = useState(newKey);
  const { busy, problem, run } = useAction();
  const inTeam = new Set(members);
  const lead_id = inTeam.has(lead) ? lead : null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const body = { name: name.trim(), lead_id, member_ids: members };
      try {
        if (team) {
          await api.PATCH("/v1/orgs/{org_id}/teams/{team_id}", {
            params: {
              path: { org_id: org, team_id: team.id },
              header: { "if-match": ifMatch(team.version) },
            },
            body,
          });
        } else {
          await data(
            api.POST("/v1/orgs/{org_id}/teams", {
              params: { path: { org_id: org }, header: { "idempotency-key": key } },
              body,
            }),
          );
        }
      } finally {
        await queries.invalidateQueries({ queryKey: ["teams", org] });
      }
      onDone();
    });
  };
  return (
    <form onSubmit={submit} className="stack">
      <Field label="Name" value={name} onChange={setName} maxLength={100} isRequired />
      <PickMany
        label="Members"
        help="Whoever you add gets every project the team is on, in the role of the team"
        value={members}
        choices={people.map((p) => ({ id: p.user_id, text: p.name }))}
        onChange={setMembers}
      />
      <Pick
        label="Team lead"
        help="Shown in the list of teams. It gives no extra rights"
        value={lead_id ?? NOBODY}
        choices={[
          { id: NOBODY, text: "None" },
          ...people
            .filter((p) => inTeam.has(p.user_id))
            .map((p) => ({ id: p.user_id, text: p.name })),
        ]}
        onChange={setLead}
      />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !name.trim()}>
        {team ? "Save" : "Create team"}
      </Button>
    </form>
  );
}
