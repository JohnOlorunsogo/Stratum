/** The people of an organization, for its administrators. */
import {
  data,
  type ImportedRow,
  ifMatch,
  type MemberDetail,
  newKey,
  type Organization,
} from "@stratum/api-client";
import { Button, Check, Dialog, Face, Field, FileButton, Find, Notice, Pick } from "@stratum/ui";
import { queryOptions, useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { TimeOff } from "./calendars.tsx";
import { api, membersQuery, meQuery, queries } from "./data.ts";
import { ROLES } from "./organizations.tsx";
import { Page, Problem, Section, Sure, when } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { surely } from "./prove.tsx";

const invitationsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["invitations", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/invitations", { params: { path: { org_id } } })),
  });
const requestsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["join-requests", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/join-requests", { params: { path: { org_id } } })),
  });
const reloadPeople = (org: string) =>
  Promise.all(
    ["people", "members", "invitations", "join-requests"].map((what) =>
      queries.invalidateQueries({ queryKey: [what, org] }),
    ),
  );

export function People({ org }: { org: Organization }) {
  return (
    <Page title="People">
      <Requests org={org.id} />
      <MemberTable org={org} />
      <Section
        title="Invite someone"
        about="They get an email with a link that works for 7 days, and only for that address."
      >
        <InviteOne org={org} />
        <InviteMany org={org.id} />
      </Section>
      <Invitations org={org} />
    </Page>
  );
}

function Requests({ org }: { org: string }) {
  const { data: requests = [] } = useQuery(requestsQuery(org));
  const { busy, problem, run } = useAction();
  if (requests.length === 0) return null;
  const decide = async (request_id: string, approve: boolean) => {
    const path = { org_id: org, request_id };
    await surely(() =>
      api.POST("/v1/orgs/{org_id}/join-requests/{request_id}/decide", {
        params: { path },
        body: { approve },
      }),
    );
    await reloadPeople(org);
  };
  return (
    <Section title="Asking to join" about="Their email address is on a domain you proved is yours.">
      <ul className="lines">
        {requests.map((r) => (
          <li key={r.id}>
            <div className="member-lead">
              <Face name={r.name} size={30} />
              <div>
                <p className="line-title">{r.name}</p>
                <p className="quiet">{r.email}</p>
              </div>
            </div>
            <div className="row">
              <Button
                aria-label={`Let ${r.name} in`}
                tip="They become a member and get an email"
                isDisabled={busy}
                onPress={() => void run(() => decide(r.id, true))}
              >
                Let in
              </Button>
              <Button
                kind="quiet"
                aria-label={`Refuse ${r.name}`}
                tip="Nothing opens to them. You can still invite them later"
                isDisabled={busy}
                onPress={() => void run(() => decide(r.id, false))}
              >
                Refuse
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <Problem>{problem}</Problem>
    </Section>
  );
}

const EXTRAS = {
  finance: "Finance: sees rates, costs and margins",
  billing: "Billing: manages the subscription",
  auditor: "Auditor: reads the audit log",
} as const;
const EXTRA_TAGS: Record<Extra, string> = {
  finance: "Finance",
  billing: "Billing",
  auditor: "Auditor",
};
type Extra = keyof typeof EXTRAS;

function MemberTable({ org }: { org: Organization }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const people = useInfiniteQuery({
    queryKey: ["people", org.id],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/people", {
          params: {
            path: { org_id: org.id },
            query: { limit: 100, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const [managing, setManaging] = useState<string | null>(null);
  if (people.error) throw people.error;
  if (!people.data) return <p role="status">Loading people</p>;
  const all = people.data.pages.flatMap((p) => p.items);
  const open = all.find((m) => m.user_id === managing);
  return (
    <>
      <table className="list people-list" aria-label="People">
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Role</th>
            <th scope="col">Sign-in</th>
            <th scope="col">
              <span className="visually-hidden">Change</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {all.map((m) => (
            <tr key={m.user_id}>
              <th scope="row">
                <div className="member-lead">
                  <PersonFace id={m.user_id} name={m.name} />
                  <div>
                    <span className="title">{m.name}</span>
                    {m.user_id === me.user.id && " (you)"}
                    <span className="quiet under">{m.email}</span>
                  </div>
                </div>
              </th>
              <td>
                <div className="role-tags">
                  <span className="tag">{ROLES[m.role]}</span>
                  {m.extras.map((x) => (
                    <span key={x} className="tag">
                      {EXTRA_TAGS[x] ?? x}
                    </span>
                  ))}
                </div>
              </td>
              <td>{m.locked ? "Locked" : m.strong ? "Two factors" : "One factor"}</td>
              <td className="col-end">
                {m.user_id !== me.user.id && (
                  <Button
                    kind="quiet"
                    aria-label={`Manage ${m.name}`}
                    onPress={() => setManaging(m.user_id)}
                  >
                    Manage
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {people.hasNextPage && (
        <Button isDisabled={people.isFetchingNextPage} onPress={() => void people.fetchNextPage()}>
          Show more
        </Button>
      )}
      <Dialog title={open?.name ?? ""} isOpen={Boolean(open)} onClose={() => setManaging(null)}>
        {open && (
          <Manage
            key={`${open.user_id} ${open.version}`}
            org={org}
            member={open}
            onDone={() => setManaging(null)}
          />
        )}
      </Dialog>
    </>
  );
}

type Step = "remove" | "owner" | "reset" | "unlock";
interface StepProps {
  button: string;
  about: string;
  more?: ReactNode;
  act: () => Promise<unknown>;
}

interface TakesOverProps {
  path: { org_id: string; user_id: string };
  heir: string | null;
  onChange: (heir: string | null) => void;
}

/** Asks who gets the open tasks of someone who is being removed. */
function TakesOver({ path, heir, onChange }: TakesOverProps) {
  const { data: open, error } = useQuery({
    queryKey: ["open-tasks", path.org_id, path.user_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/members/{user_id}/open-tasks", { params: { path } })),
    staleTime: 0,
  });
  const { data: members = [] } = useQuery(membersQuery(path.org_id));
  if (error) return <Problem>Their open tasks could not be counted. Try again</Problem>;
  if (!open) return <p role="status">Counting their open tasks</p>;
  if (open.count === 0) return <p>They own no open tasks.</p>;
  return (
    <>
      <p>
        They own <strong>{open.count === 1 ? "1 open task" : `${open.count} open tasks`}</strong>.
      </p>
      <Find
        label="Who takes over"
        value={heir}
        choices={members
          .filter((m) => m.role !== "guest" && m.user_id !== path.user_id)
          .map((m) => ({ id: m.user_id, text: m.name }))}
        onChange={onChange}
        hint="Leave empty for nobody: project leads then see these tasks under Needs an owner"
      />
      <p className="quiet">
        Tasks in private projects this person is not on are left without an owner too, so nothing
        private opens to them.
      </p>
    </>
  );
}

const STEP_TIPS: Record<Step, string> = {
  remove: "You choose who takes over their open tasks first",
  owner: "There is a step to confirm. You stay on as an administrator",
  reset: "For someone who lost every way to sign in. Emails them a link",
  unlock: "They were closed out after a reset by another organization",
};

function Manage(props: { org: Organization; member: MemberDetail; onDone: () => void }) {
  const { org, member, onDone } = props;
  const [role, setRole] = useState(member.role);
  const [extras, setExtras] = useState<Extra[]>(member.extras);
  const [step, setStep] = useState<Step | null>(null);
  const [heir, setHeir] = useState<string | null>(null);
  const { busy, problem, run } = useAction();
  const path = { org_id: org.id, user_id: member.user_id };
  const iOwn = org.role === "owner";
  // Only owners touch owners
  const mine = iOwn || member.role !== "owner";

  const save = async () => {
    try {
      await surely(() =>
        api.PATCH("/v1/orgs/{org_id}/members/{user_id}", {
          params: { path, header: { "if-match": ifMatch(member.version) } },
          body: { ...(role !== member.role && role !== "guest" ? { role } : {}), extras },
        }),
      );
    } finally {
      await reloadPeople(org.id);
    }
    onDone();
  };

  const steps: Record<Step, StepProps> = {
    remove: {
      button: "Remove from organization",
      about: `${member.name} loses access at once, and open screens close within a minute. What they did stays.`,
      more: <TakesOver path={path} heir={heir} onChange={setHeir} />,
      act: () =>
        api.DELETE("/v1/orgs/{org_id}/members/{user_id}", {
          params: { path, query: heir ? { hand_over_to: heir } : {} },
        }),
    },
    owner: {
      button: "Hand over ownership",
      about: `${member.name} becomes an owner, and you become an administrator. Only an owner can undo this.`,
      act: async () => {
        await api.POST("/v1/orgs/{org_id}/ownership", {
          params: { path: { org_id: org.id } },
          body: { user_id: member.user_id },
        });
        await queries.invalidateQueries({ queryKey: ["me"] });
      },
    },
    reset: {
      button: "Reset their sign-in",
      about:
        "For someone who lost every way to sign in. We email them a link to set it up again. When" +
        " they use it, their old ways to sign in and all their sessions end. Make sure it is" +
        " really them who asked.",
      act: () => api.POST("/v1/orgs/{org_id}/members/{user_id}/reset", { params: { path } }),
    },
    unlock: {
      button: "Let them back in",
      about:
        "Another organization reset how this person signs in, so they were closed out here. Check" +
        " with them that it was really them.",
      act: () => api.POST("/v1/orgs/{org_id}/members/{user_id}/unlock", { params: { path } }),
    },
  };

  if (step) {
    const { button, about, more, act } = steps[step];
    return (
      <>
        <p>{about}</p>
        {more}
        <Problem>{problem}</Problem>
        <div className="row">
          <Button
            kind="primary"
            isDisabled={busy}
            onPress={() =>
              void run(async () => {
                await surely(act);
                onDone();
                await reloadPeople(org.id);
              })
            }
          >
            {button}
          </Button>
          <Button kind="quiet" onPress={() => setStep(null)}>
            Back
          </Button>
        </div>
      </>
    );
  }
  if (!mine) return <p>Only an owner can change another owner.</p>;
  const roles = (["owner", "administrator", "member"] as const).filter(
    (r) => iOwn || r !== "owner",
  );
  const offered: Step[] = [
    member.locked ? "unlock" : "reset",
    ...(iOwn && member.role !== "owner" && !member.locked ? (["owner"] as const) : []),
    "remove",
  ];
  return (
    <div className="dialog-groups">
      {member.role === "guest" ? (
        <p>A guest sees only the projects they were added to.</p>
      ) : (
        <div className="panel-group">
          <Pick
            label="Role"
            help="Administrators run people, teams and settings. Only owners can make owners"
            value={role as Exclude<typeof role, "guest">}
            choices={roles.map((r) => ({ id: r, text: ROLES[r] }))}
            onChange={setRole}
          />
          <fieldset className="checks" disabled={!iOwn}>
            <legend>Also allowed{!iOwn && " (only an owner can change these)"}</legend>
            {(Object.keys(EXTRAS) as Extra[]).map((x) => (
              <Check
                key={x}
                isDisabled={!iOwn}
                isSelected={extras.includes(x)}
                onChange={(on) => setExtras(on ? [...extras, x] : extras.filter((e) => e !== x))}
              >
                {EXTRAS[x]}
              </Check>
            ))}
          </fieldset>
          <Problem>{problem}</Problem>
          <Button kind="primary" isDisabled={busy} onPress={() => void run(save)}>
            Save
          </Button>
        </div>
      )}
      <details>
        <summary>Time off</summary>
        <div className="stack">
          <TimeOff org={org.id} user={member.user_id} name={member.name} />
        </div>
      </details>
      <div className="row dialog-more">
        {offered.map((s) => (
          <Button key={s} kind="quiet" tip={STEP_TIPS[s]} onPress={() => setStep(s)}>
            {steps[s].button}
          </Button>
        ))}
      </div>
    </div>
  );
}

type Invited = "member" | "administrator" | "owner";

function InviteOne({ org }: { org: Organization }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Invited>("member");
  const [sent, setSent] = useState<string | null>(null);
  const { busy, problem, run } = useAction();
  // Kept until it is sent, so pressing again after a lost reply cannot send two
  const attempt = useRef({ what: "", key: "" });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSent(null);
    void run(async () => {
      const body = { email: email.trim(), role };
      const what = JSON.stringify(body);
      if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
      const key = attempt.current.key;
      await surely(() =>
        api.POST("/v1/orgs/{org_id}/invitations", {
          params: { path: { org_id: org.id }, header: { "idempotency-key": key } },
          body,
        }),
      );
      attempt.current = { what: "", key: "" };
      setEmail("");
      setSent(body.email);
      await reloadPeople(org.id);
    });
  };
  const roles: Invited[] = [
    "member",
    "administrator",
    ...(org.role === "owner" ? (["owner"] as const) : []),
  ];
  return (
    <form onSubmit={submit} className="stack">
      <div className="pair">
        <Field label="Email" type="email" value={email} onChange={setEmail} isRequired />
        <Pick
          label="Role"
          help="You can change it later. Clients are invited from a project, not here"
          value={role}
          choices={roles.map((r) => ({ id: r, text: ROLES[r] }))}
          onChange={setRole}
        />
      </div>
      <Problem>{problem}</Problem>
      {sent && (
        <Notice>
          <p>Invitation sent to {sent}</p>
        </Notice>
      )}
      <Button
        type="submit"
        kind="primary"
        tip="The link works for 7 days, and only for this address"
        isDisabled={busy}
      >
        Send invitation
      </Button>
    </form>
  );
}

const RESULTS: Record<string, string> = {
  already_member: "Already a member",
  not_an_email: "Not an email address",
  repeated: "Twice in the file",
  unknown_role: "The role must be member or administrator",
  too_many_requests: "Invited too often. Try again in an hour",
};

function InviteMany({ org }: { org: string }) {
  const [rows, setRows] = useState<ImportedRow[] | null>(null);
  const { busy, problem, run } = useAction();
  const send = async (file: File) => {
    setRows(null);
    const body = { csv: await file.text() };
    const params = { path: { org_id: org }, header: { "idempotency-key": newKey() } };
    const reply = await surely(() =>
      data(api.POST("/v1/orgs/{org_id}/invitations/import", { params, body })),
    );
    setRows(reply.rows);
    await reloadPeople(org);
  };
  const failed = rows?.filter((r) => r.result !== "invited") ?? [];
  return (
    <div className="stack">
      <p className="quiet">
        Or up to 200 people at once, from a CSV file with a column named email and, if you like, one
        named role.
      </p>
      <FileButton
        accept={[".csv", "text/csv"]}
        tip="Sends the invitations at once, then shows which lines did not work"
        isDisabled={busy}
        onPick={(file) => void run(() => send(file))}
      >
        {busy ? "Inviting…" : "Choose a CSV file"}
      </FileButton>
      <Problem>{problem}</Problem>
      {rows && (
        <Notice tone={failed.length > 0 ? "problem" : "plain"}>
          <p>
            {rows.length - failed.length} of {rows.length} invited
          </p>
          {failed.length > 0 && (
            <ul>
              {failed.map((r) => (
                <li key={r.row}>
                  Line {r.row}, {r.email || "no email"}:{" "}
                  {RESULTS[r.result] ?? "Could not be invited"}
                </li>
              ))}
            </ul>
          )}
        </Notice>
      )}
    </div>
  );
}

function Invitations({ org: { id: org, role } }: { org: Organization }) {
  const { data: invitations = [] } = useQuery(invitationsQuery(org));
  const { busy, problem, run } = useAction();
  const [going, setGoing] = useState<{ id: string; email: string } | null>(null);
  if (invitations.length === 0) return null;
  const path = (invitation_id: string) => ({ path: { org_id: org, invitation_id } });
  const resend = async (id: string) => {
    const params = path(id);
    await surely(() =>
      api.POST("/v1/orgs/{org_id}/invitations/{invitation_id}/resend", { params }),
    );
    await reloadPeople(org);
  };
  const withdraw = async () => {
    const params = path(going?.id as string);
    await api.DELETE("/v1/orgs/{org_id}/invitations/{invitation_id}", { params });
    await reloadPeople(org);
  };
  return (
    <Section title="Invited, not here yet">
      <ul className="lines">
        {invitations.map((i) => (
          <li key={i.id}>
            <div>
              <p className="line-title">{i.email}</p>
              <p className="quiet">
                {ROLES[i.role]} · {i.expired ? "Expired" : "Works until"} {when(i.expires_at)}
              </p>
            </div>
            <div className="row">
              {(role === "owner" || i.role !== "owner") && (
                <Button
                  aria-label={`Send again to ${i.email}`}
                  tip="Another email, and 7 more days to use it"
                  isDisabled={busy}
                  onPress={() => void run(() => resend(i.id))}
                >
                  Send again
                </Button>
              )}
              <Button
                kind="quiet"
                aria-label={`Withdraw the invitation to ${i.email}`}
                onPress={() => setGoing(i)}
              >
                Withdraw
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <Problem>{problem}</Problem>
      <Sure
        title="Withdraw the invitation?"
        button="Withdraw"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={withdraw}
      >
        <p>The link we sent to {going?.email} stops working.</p>
      </Sure>
    </Section>
  );
}
