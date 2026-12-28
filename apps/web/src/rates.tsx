/** Job roles, who holds them, and the rates that count for more than one project. */
import {
  ifMatch,
  type JobRole,
  newKey,
  type Organization,
  type PersonRole,
} from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Button, DateInput, Dialog, Field, Find } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { api, clientsQuery, membersQuery } from "./data.ts";
import { CURRENCIES } from "./numbers.ts";
import { Page, Problem, Section, Sure } from "./parts.tsx";
import { Loading } from "./project.tsx";
import { onDay } from "./projects.tsx";
import { RateCardBox } from "./rate-card.tsx";
import { jobRolesQuery, rateCardsQuery, reloadTime } from "./time.ts";

export function Rates({ org }: { org: Organization }) {
  const roles = useQuery(jobRolesQuery(org.id));
  const cards = useQuery(rateCardsQuery(org.id));
  const { data: members } = useQuery(membersQuery(org.id));
  const failed = roles.error ?? cards.error;
  if (failed) throw failed;
  if (!roles.data || !cards.data || !members) {
    return (
      <Page title="Rates">
        <Loading what="the rates" />
      </Page>
    );
  }
  const usual = cards.data.filter((c) => !c.client_id);
  return (
    <Page title="Rates">
      <Usual org={org.id} cards={usual} />
      <Section
        title="Clients"
        about="They count before the usual rates, on every project of the client. Add them on the client’s own page."
      >
        {cards.data.every((c) => !c.client_id) && <p>No client has rates of its own.</p>}
        {cards.data
          .filter((c) => c.client_id)
          .map((c) => (
            <RateCardBox
              key={c.id}
              title={c.client_name ?? "A client"}
              org={org.id}
              card={c}
              subject={{}}
              currency={c.currency}
              may
            />
          ))}
      </Section>
      <Roles org={org.id} roles={roles.data.roles} />
      <Held org={org.id} members={members} roles={roles.data.roles} held={roles.data.people} />
    </Page>
  );
}

function Usual({
  org,
  cards,
}: {
  org: string;
  cards: Parameters<typeof RateCardBox>[0]["card"][];
}) {
  const [currency, setCurrency] = useState<string | null>(null);
  const { data: clients = [] } = useQuery(clientsQuery(org));
  const has = new Set(cards.map((c) => c?.currency));
  // Of a currency a client pays in, and nothing says yet what an hour costs
  const missing = [...new Set(clients.map((c) => c.currency))].filter((c) => !has.has(c));
  const fresh = currency && !has.has(currency) ? currency : null;
  return (
    <Section
      title="Usual rates"
      about="What an hour costs unless a client or a project says otherwise."
    >
      {cards.map(
        (c) =>
          c && (
            <RateCardBox
              key={c.id}
              title={`Usual rates in ${c.currency}`}
              org={org}
              card={c}
              subject={{}}
              currency={c.currency}
              may
            />
          ),
      )}
      {missing.length > 0 && (
        <p>Some clients pay in {missing.join(", ")}, which has no usual rates yet.</p>
      )}
      <Find
        key={has.size}
        label="Add rates in another currency"
        help="For clients who pay in it. Each currency has usual rates of its own"
        value={fresh}
        choices={CURRENCIES.filter((c) => !has.has(c.id))}
        onChange={setCurrency}
      />
      {fresh && (
        <RateCardBox
          title={`Usual rates in ${fresh}`}
          org={org}
          card={null}
          subject={{}}
          currency={fresh}
          may
        />
      )}
    </Section>
  );
}

function Roles({ org, roles }: { org: string; roles: JobRole[] }) {
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState<JobRole | null>(null);
  const [going, setGoing] = useState<JobRole | null>(null);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const add = (e: FormEvent) => {
    e.preventDefault();
    const wanted = name.trim();
    if (!wanted) return;
    if (attempt.current.what !== wanted) attempt.current = { what: wanted, key: newKey() };
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/job-roles", {
        params: { path: { org_id: org }, header: { "idempotency-key": attempt.current.key } },
        body: { name: wanted },
      });
      attempt.current = { what: "", key: "" };
      setName("");
      await reloadTime(org);
    });
  };
  return (
    <Section
      title="Job roles"
      about="Such as Designer or Senior engineer. They only set what an hour costs."
    >
      {roles.length > 0 && (
        <ul className="lines lines-tools" aria-label="Job roles">
          {roles.map((r) => (
            <li key={r.id}>
              <span className="line-title">{r.name}</span>
              <div className="row">
                <Button kind="quiet" aria-label={`Rename ${r.name}`} onPress={() => setRenaming(r)}>
                  Rename
                </Button>
                <Button kind="quiet" aria-label={`Remove ${r.name}`} onPress={() => setGoing(r)}>
                  Remove
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <form className="inline-form" onSubmit={add}>
        <Field label="New job role" value={name} onChange={setName} maxLength={100} />
        <Button type="submit" isDisabled={busy || !name.trim()}>
          Add
        </Button>
      </form>
      <Problem>{problem}</Problem>
      <Dialog title="Rename job role" isOpen={renaming !== null} onClose={() => setRenaming(null)}>
        {renaming && <Rename org={org} role={renaming} onDone={() => setRenaming(null)} />}
      </Dialog>
      <Sure
        title={`Remove ${going?.name}?`}
        button="Remove job role"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/job-roles/{role_id}", {
            params: { path: { org_id: org, role_id: going?.id ?? "" } },
          });
          await reloadTime(org);
        }}
      >
        <p>A role that still has rates or people cannot be removed.</p>
      </Sure>
    </Section>
  );
}

function Rename({ org, role, onDone }: { org: string; role: JobRole; onDone: () => void }) {
  const [name, setName] = useState(role.name);
  const { busy, problem, run } = useAction();
  const against = useVersion(role.version);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await against((version) =>
            api.PUT("/v1/orgs/{org_id}/job-roles/{role_id}", {
              params: {
                path: { org_id: org, role_id: role.id },
                header: { "if-match": ifMatch(version) },
              },
              body: { name: name.trim() },
            }),
          );
          await reloadTime(org);
          onDone();
        });
      }}
    >
      <Field label="Name" value={name} onChange={setName} maxLength={100} autoFocus />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !name.trim()}>
        Save
      </Button>
    </form>
  );
}

type Person = { user_id: string; name: string };

interface HeldProps {
  org: string;
  members: Person[];
  roles: JobRole[];
  held: PersonRole[];
}

function Held({ org, members, roles, held }: HeldProps) {
  const [open, setOpen] = useState<Person | null>(null);
  const now = today();
  if (roles.length === 0) return null;
  const roleOf = (user: string) =>
    held
      .filter((h) => h.user_id === user && h.valid_from <= now)
      .sort((a, b) => (a.valid_from < b.valid_from ? 1 : -1))[0];
  return (
    <Section
      title="Who has which role"
      about="Someone can change role. Time keeps the role of its day."
    >
      <ul className="lines" aria-label="People and job roles">
        {members.map((m) => {
          const role = roles.find((r) => r.id === roleOf(m.user_id)?.role_id);
          return (
            <li key={m.user_id}>
              <div>
                <p className="line-title">{m.name}</p>
                <p className="quiet">{role ? role.name : "No job role"}</p>
              </div>
              <Button
                kind="quiet"
                aria-label={`Change the job role of ${m.name}`}
                onPress={() => setOpen(m)}
              >
                Change
              </Button>
            </li>
          );
        })}
      </ul>
      <Dialog title={open?.name ?? ""} isOpen={open !== null} onClose={() => setOpen(null)}>
        {open && (
          <ChangeRole
            org={org}
            user={open.user_id}
            roles={roles}
            held={held.filter((h) => h.user_id === open.user_id)}
            onDone={() => setOpen(null)}
          />
        )}
      </Dialog>
    </Section>
  );
}

interface ChangeRoleProps {
  org: string;
  user: string;
  roles: JobRole[];
  held: PersonRole[];
  onDone: () => void;
}

function ChangeRole({ org, user, roles, held, onDone }: ChangeRoleProps) {
  const [role, setRole] = useState<string | null>(null);
  const [from, setFrom] = useState<string | null>(today());
  const { busy, problem, run } = useAction();
  const save = (now: { role_id: string; valid_from: string }[]) =>
    run(async () => {
      await api.PUT("/v1/orgs/{org_id}/members/{user_id}/job-roles", {
        params: { path: { org_id: org, user_id: user } },
        body: { roles: now.map(({ role_id, valid_from }) => ({ role_id, valid_from })) },
      });
      await reloadTime(org);
    });
  const sorted = [...held].sort((a, b) => (a.valid_from < b.valid_from ? -1 : 1));
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (!role || !from) return;
        const others = held.filter((h) => h.valid_from !== from);
        void save([...others, { role_id: role, valid_from: from }]).then((ok) => ok && onDone());
      }}
    >
      {sorted.length > 0 && (
        <ul className="lines" aria-label="Job roles so far">
          {sorted.map((h) => {
            const name = roles.find((r) => r.id === h.role_id)?.name;
            return (
              <li key={h.valid_from}>
                <span>
                  {name}, from {onDay(h.valid_from)}
                </span>
                <Button
                  kind="quiet"
                  isDisabled={busy}
                  aria-label={`Remove ${name} from ${h.valid_from}`}
                  tip="Removed at once, without asking. An earlier role then counts for those days"
                  onPress={() => void save(held.filter((x) => x !== h))}
                >
                  Remove
                </Button>
              </li>
            );
          })}
        </ul>
      )}
      <Find
        label="Job role"
        value={role}
        choices={roles.map((r) => ({ id: r.id, text: r.name }))}
        onChange={setRole}
      />
      <DateInput
        label="From"
        help="Work from this day on takes the rate of the role. Approved time keeps its rate"
        value={from}
        onChange={setFrom}
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !role || !from}>
          Save
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Close
        </Button>
      </div>
    </form>
  );
}
