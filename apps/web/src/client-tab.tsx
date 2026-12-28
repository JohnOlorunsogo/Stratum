/** The client's side of a project, for the team: what was asked, what is shared, and with whom. */
import {
  type ApprovalView,
  data,
  type GuestInvitation,
  type ProjectView,
  type Suggested,
} from "@stratum/api-client";
import { teamRound } from "@stratum/shared/client-words";
import { Button, Field, Tip } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { useAction } from "./action.ts";
import { AskApproval } from "./ask-approval.tsx";
import {
  approvalsQuery,
  portalQuery,
  projectClientsQuery,
  reloadClientSide,
} from "./client-data.ts";
import { api, meQuery, projectQuery, useLiveProject } from "./data.ts";
import { Problem, Section, Sure, when } from "./parts.tsx";
import { Loading, ProjectHead } from "./project.tsx";
import { onDay } from "./projects.tsx";
import { Rounds, Stamp } from "./rounds.tsx";

export function ClientTab({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const view = useQuery(projectQuery(org, project));
  const asked = useQuery(approvalsQuery(org, project));
  const seen = useQuery(portalQuery(org, project));
  const clients = useQuery(projectClientsQuery(org, project));
  const failed = [view, asked, seen, clients].find((q) => q.error && !q.data)?.error;
  if (failed) throw failed;
  if (!view.data || !asked.data || !seen.data || !clients.data) return <Loading />;
  const { items, files } = seen.data;
  // What waits comes first. The others stay in the order they were asked
  const approvals = [
    ...asked.data.filter((a) => a.state === "asked"),
    ...asked.data.filter((a) => a.state !== "asked"),
  ];
  const params = { org, project };
  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view.data} page="Client" />
      <p className="client-look">
        <Tip text="Opens their page as a preview. Only they can answer and write there">
          <Link to="/o/$org/portal/$project" params={params}>
            See the project as the client does
          </Link>
        </Tip>
      </p>
      <Section
        title="Approvals"
        about="Ask from a milestone, or from a version of a file. Every round stays on record."
      >
        {approvals.length === 0 && <p>Nothing was asked yet.</p>}
        {approvals.map((a) => (
          <OneApproval key={a.id} org={org} view={view.data} approval={a} />
        ))}
      </Section>
      <Section
        title="What the client sees"
        about="Tasks are shared from the task itself, files by version. All else stays with your team."
      >
        {items.length + files.length === 0 && <p>Nothing is shared yet.</p>}
        {items.length > 0 && (
          <ul className="lines" aria-label="Shared tasks">
            {items.map((t) => (
              <li key={t.id}>
                <Link to="/o/$org/p/$project" params={params} search={{ task: t.id }}>
                  {t.title}
                </Link>
                <span className="quiet">
                  {t.waits_for_client ? "The client’s turn" : t.due_on && onDay(t.due_on)}
                </span>
              </li>
            ))}
          </ul>
        )}
        {files.length > 0 && (
          <ul className="lines" aria-label="Shared files">
            {files.map((f) => (
              <li key={f.id}>
                <Link to="/o/$org/p/$project/files" params={params} search={{ file: f.id }}>
                  {f.name}
                </Link>
                <span className="quiet">Version {f.number}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <People org={org} view={view.data} found={clients.data} />
    </section>
  );
}

interface OneProps {
  org: string;
  view: ProjectView;
  approval: ApprovalView;
}

function OneApproval({ org, view, approval: a }: OneProps) {
  const [doing, setDoing] = useState<"withdraw" | "ask" | null>(null);
  const may = view.actions.includes("can_share_with_client");
  const [newest] = a.rounds;
  if (!newest) return null;
  const params = { org, project: view.id };
  return (
    <article className="approval" aria-label={newest.title}>
      <header>
        <h3>
          {a.about === "task" ? (
            <Link to="/o/$org/p/$project" params={params} search={{ task: a.about_id }}>
              {newest.title}
            </Link>
          ) : (
            <Link to="/o/$org/p/$project/files" params={params} search={{ file: a.about_id }}>
              {newest.title}
            </Link>
          )}
        </h3>
        <Stamp standing={a.state} reader="team" />
      </header>
      <Rounds about={newest.title} rounds={a.rounds.map(teamRound)} reader="team" />
      {may && a.state === "asked" && (
        <Button kind="quiet" onPress={() => setDoing("withdraw")}>
          Take the question back
        </Button>
      )}
      {may && a.about === "task" && a.state !== "asked" && a.state !== "approved" && (
        <Button
          tip="Begins a new round. The earlier answers stay on record"
          onPress={() => setDoing("ask")}
        >
          Ask again
        </Button>
      )}
      {may && a.about === "file" && a.state === "changes_requested" && (
        <p className="quiet">Add a new version of the file, then ask for approval of that one.</p>
      )}
      <Sure
        title="Take the question back?"
        button="Take it back"
        isOpen={doing === "withdraw"}
        onClose={() => setDoing(null)}
        onSure={async () => {
          await data(
            api.POST("/v1/orgs/{org_id}/approvals/{approval_id}/withdraw", {
              params: { path: { org_id: org, approval_id: a.id } },
            }),
          );
          await reloadClientSide(org, view.id);
        }}
      >
        <p>
          The client can’t answer it any more. What you shared for it stays shared until you stop
          sharing it.
        </p>
      </Sure>
      {a.about === "task" && (
        <AskApproval
          org={org}
          project={view.id}
          what={{ task_id: a.about_id }}
          name={newest.title}
          isOpen={doing === "ask"}
          onClose={() => setDoing(null)}
        />
      )}
    </article>
  );
}

// --- people -------------------------------------------------------------------

interface PeopleProps {
  org: string;
  view: ProjectView;
  found: {
    people: { user_id: string; name: string; email: string }[];
    invitations: GuestInvitation[];
    suggested: Suggested[];
  };
}

function People({ org, view, found }: PeopleProps) {
  const leads = view.actions.includes("can_manage") && !view.archived_at;
  const [email, setEmail] = useState("");
  const [going, setGoing] = useState<{ user_id: string; name: string } | null>(null);
  const { busy, problem, run } = useAction();
  const path = { org_id: org, project_id: view.id };
  const invite = (to: string) =>
    run(async () => {
      await data(
        api.POST("/v1/orgs/{org_id}/projects/{project_id}/clients", {
          params: { path },
          body: { email: to },
        }),
      );
      await reloadClientSide(org, view.id);
    });
  const withdraw = (invitation_id: string) =>
    run(async () => {
      await api.DELETE(
        "/v1/orgs/{org_id}/projects/{project_id}/clients/invitations/{invitation_id}",
        { params: { path: { ...path, invitation_id } } },
      );
      await reloadClientSide(org, view.id);
    });
  return (
    <Section
      title="Clients on this project"
      about={
        leads
          ? "They sign in with an account of their own and see only what is shared. Each of them can approve."
          : "The project’s leads invite clients."
      }
    >
      {found.people.length === 0 && found.invitations.length === 0 && <p>Nobody yet.</p>}
      {found.people.length > 0 && (
        <ul className="lines" aria-label="Clients">
          {found.people.map((p) => (
            <li key={p.user_id}>
              <div>
                <p className="line-title">{p.name}</p>
                <p className="quiet">{p.email}</p>
              </div>
              {leads && (
                <Button kind="quiet" aria-label={`Remove ${p.name}`} onPress={() => setGoing(p)}>
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {found.invitations.length > 0 && (
        <ul className="lines" aria-label="Invited">
          {found.invitations.map((i) => (
            <li key={i.id}>
              <div>
                <p className="line-title">{i.email}</p>
                <p className="quiet">
                  {i.expired ? "The invitation has expired" : <>Invited {when(i.sent_at)}</>}
                </p>
              </div>
              {leads && (
                <div className="row">
                  <Button
                    kind="quiet"
                    isDisabled={busy}
                    aria-label={`Send again to ${i.email}`}
                    tip="Emails them once more. The invitation then works for 7 days from now"
                    onPress={() => void invite(i.email)}
                  >
                    Send again
                  </Button>
                  <Button
                    kind="quiet"
                    isDisabled={busy}
                    aria-label={`Withdraw the invitation of ${i.email}`}
                    tip="They can no longer come to this project with it. They are not told"
                    onPress={() => void withdraw(i.id)}
                  >
                    Withdraw
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {leads && found.suggested.length > 0 && (
        <ul className="lines" aria-label="Contacts of the client">
          {found.suggested.map((s) => (
            <li key={s.email}>
              <div>
                <p className="line-title">{s.name}</p>
                <p className="quiet">{s.email}, a contact of this client</p>
              </div>
              <Button
                isDisabled={busy}
                aria-label={`Invite ${s.name}`}
                tip="They get an email at once. The invitation works for 7 days"
                onPress={() => void invite(s.email)}
              >
                Invite
              </Button>
            </li>
          ))}
        </ul>
      )}
      {leads && (
        <form
          className="inline-form"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void invite(email.trim()).then((ok) => ok && setEmail(""));
          }}
        >
          <Field
            label="Email of a client"
            help="Someone who works for your client. Add colleagues under Members instead"
            type="email"
            value={email}
            onChange={setEmail}
            maxLength={254}
          />
          <Button
            type="submit"
            tip="They get an email at once. The invitation works for 7 days"
            isDisabled={busy || !email.trim()}
          >
            Invite
          </Button>
        </form>
      )}
      <Problem>{problem}</Problem>
      <Sure
        title={`Remove ${going?.name ?? ""}?`}
        button="Remove"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/projects/{project_id}/members/{principal_id}", {
            params: { path: { ...path, principal_id: going?.user_id as string } },
          });
          await reloadClientSide(org, view.id);
        }}
      >
        <p>They can’t open this project any more. What they decided and wrote stays.</p>
      </Sure>
    </Section>
  );
}
