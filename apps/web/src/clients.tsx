/** Clients: the companies that projects are for, and whom to talk to there. */
import {
  type Client,
  type ClientView,
  type Contact,
  data,
  ifMatch,
  newKey,
  type Organization,
} from "@stratum/api-client";
import { Button, Dialog, Face, Field, Find, HealthMark } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { type FormEvent, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api, clientQuery, clientsQuery, queries } from "./data.ts";
import { CURRENCIES, currencyName } from "./numbers.ts";
import { Empty, Page, Problem, Section, Sure } from "./parts.tsx";
import { STATUSES } from "./projects.tsx";
import { RateCardBox } from "./rate-card.tsx";
import { rateCardsQuery } from "./time.ts";

export function Clients({ org }: { org: string }) {
  const clients = useQuery(clientsQuery(org));
  const [typed, setTyped] = useState("");
  const [adding, setAdding] = useState(false);
  const navigate = useNavigate();
  if (clients.error && !clients.data) throw clients.error;
  const q = typed.trim().toLowerCase();
  const found = clients.data?.filter((c) => c.name.toLowerCase().includes(q));
  return (
    <Page title="Clients">
      <div className="filters">
        <Field label="Find a client" value={typed} onChange={setTyped} maxLength={200} isSearch />
        <Button
          tip="Adds a company you work for. All your colleagues see it"
          onPress={() => setAdding(true)}
        >
          New client
        </Button>
      </div>
      {!found && <p role="status">Loading clients</p>}
      {found?.length === 0 && (
        <Empty
          scene={q ? "nothing-found" : "clients-none"}
          title={q ? "Nothing found" : "No clients yet"}
        >
          <p>
            {q
              ? "No client has this in its name."
              : "Add the companies you work for, then choose one for each project."}
          </p>
        </Empty>
      )}
      {found && found.length > 0 && (
        <table className="list" aria-label="Clients">
          <thead>
            <tr>
              <th scope="col">Client</th>
              <th scope="col">Contacts</th>
              <th scope="col">Currency</th>
            </tr>
          </thead>
          <tbody>
            {found.map((c) => (
              <tr key={c.id}>
                <th scope="row">
                  <div className="member-lead">
                    <Face name={c.name} size={30} />
                    <Link to="/o/$org/clients/$client" params={{ org, client: c.id }}>
                      {c.name}
                    </Link>
                  </div>
                </th>
                <td>{c.contacts.map((k) => k.name).join(", ") || "None"}</td>
                <td className="code">{c.currency}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Dialog title="New client" isOpen={adding} onClose={() => setAdding(false)}>
        <Edit
          org={org}
          client={null}
          onDone={(made) =>
            void navigate({ to: "/o/$org/clients/$client", params: { org, client: made.id } })
          }
        />
      </Dialog>
    </Page>
  );
}

export function ClientPage({ org, client: id }: { org: Organization; client: string }) {
  const { data: client, error } = useQuery(clientQuery(org.id, id));
  const [editing, setEditing] = useState(false);
  const [going, setGoing] = useState(false);
  const navigate = useNavigate();
  if (error) throw error;
  if (!client) return <Page title="Client">{<p role="status">Loading the client</p>}</Page>;
  const administers = org.role === "owner" || org.role === "administrator";
  const params = { org: org.id };
  const remove = async () => {
    await api.DELETE("/v1/orgs/{org_id}/clients/{client_id}", {
      params: { path: { org_id: org.id, client_id: id } },
    });
    await navigate({ to: "/o/$org/clients", params });
    queries.removeQueries({ queryKey: ["clients", org.id, id] });
    await queries.invalidateQueries({ queryKey: ["clients", org.id] });
  };
  return (
    <section className="sheet" aria-labelledby="page-title">
      <title>{`${client.name} · Stratum`}</title>
      <div className="client-head-pane">
        <header className="client-head-top">
          <div className="member-lead">
            <Face name={client.name} size={40} />
            <div>
              <h1 id="page-title">{client.name}</h1>
              <p className="client-currency">
                <span className="code code-chip">{client.currency}</span>
                <span className="quiet">Works in {currencyName(client.currency)}.</span>
              </p>
            </div>
          </div>
          {client.may_change ? (
            <div className="row">
              <Button
                tip="Its name, its currency and whom to talk to there"
                onPress={() => setEditing(true)}
              >
                Change client
              </Button>
              {administers && (
                <Button
                  kind="quiet"
                  tip="Works only when no project is for this client any more"
                  onPress={() => setGoing(true)}
                >
                  Remove client
                </Button>
              )}
            </div>
          ) : (
            <p className="quiet">
              Administrators and leads of this client’s projects can change these details.
            </p>
          )}
        </header>
        <div className="client-contacts">
          {client.contacts.length === 0 && <p className="quiet">Nobody named yet.</p>}
          <ul className="lines">
            {client.contacts.map((c) => (
              <li key={`${c.name} ${c.email}`}>
                <div>
                  <p className="line-title">{c.name}</p>
                  <p className="links">
                    {c.email && <a href={`mailto:${encodeURIComponent(c.email)}`}>{c.email}</a>}
                    {c.phone && <a href={`tel:${c.phone.replace(/[^+\d]/g, "")}`}>{c.phone}</a>}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>
      {administers && <ClientRates org={org.id} client={client} />}
      <Section title="Projects" about="Only the ones you can open.">
        {client.projects.length === 0 && <p>None that you can open.</p>}
        <ul className="lines">
          {client.projects.map((p) => (
            <li key={p.id}>
              <div>
                <Link
                  to="/o/$org/p/$project"
                  params={{ org: org.id, project: p.id }}
                  className="line-title"
                >
                  {p.name}
                </Link>
                <p className="quiet">{STATUSES[p.status]}</p>
              </div>
              {p.health && <HealthMark health={p.health} />}
            </li>
          ))}
        </ul>
      </Section>
      <Dialog title={client.name} isOpen={editing} onClose={() => setEditing(false)}>
        <Edit org={org.id} client={client} onDone={() => setEditing(false)} />
      </Dialog>
      <Sure
        title={`Remove ${client.name}?`}
        button="Remove client"
        isOpen={going}
        onClose={() => setGoing(false)}
        onSure={remove}
      >
        <p>The client and its contacts are deleted for good.</p>
      </Sure>
    </section>
  );
}

function ClientRates({ org, client }: { org: string; client: ClientView }) {
  const { data: cards } = useQuery(rateCardsQuery(org));
  if (!cards) return null;
  const mine = cards.filter((c) => c.client_id === client.id);
  // The client may have changed its currency since. Then a new card is needed, and the old one stays
  const has = mine.some((c) => c.currency === client.currency);
  const box = { org, subject: { client_id: client.id }, may: true };
  return (
    <Section
      title="Rates"
      about="They count on every project of this client, before the usual rates."
    >
      {mine.map((c) => (
        <RateCardBox
          key={c.id}
          title={`Rates in ${c.currency}`}
          card={c}
          currency={c.currency}
          {...box}
        />
      ))}
      {!has && (
        <RateCardBox
          title={`Rates in ${client.currency}`}
          card={null}
          currency={client.currency}
          {...box}
        />
      )}
    </Section>
  );
}

const EMPTY = { name: "", email: "", phone: "" };
type Line = typeof EMPTY & { key: string };
const line = (c: Contact | null): Line => ({
  key: crypto.randomUUID(),
  name: c?.name ?? "",
  email: c?.email ?? "",
  phone: c?.phone ?? "",
});

interface EditProps {
  org: string;
  client: ClientView | null;
  onDone: (saved: Client) => void;
}

function Edit({ org, client, onDone }: EditProps) {
  // As it was when the dialog opened, so a change by someone else is noticed
  const base = useRef(client);
  const [name, setName] = useState(client?.name ?? "");
  const [currency, setCurrency] = useState<string | null>(client?.currency ?? null);
  const [contacts, setContacts] = useState(() => (client?.contacts ?? [null]).map(line));
  const [key] = useState(newKey);
  const { busy, problem, run } = useAction();
  const set = (at: string, change: Partial<Line>) =>
    setContacts(contacts.map((c) => (c.key === at ? { ...c, ...change } : c)));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const body = {
        name: name.trim(),
        currency: currency as string,
        contacts: contacts
          .filter((c) => c.name.trim() || c.email.trim() || c.phone.trim())
          .map((c) => ({
            name: c.name.trim(),
            email: c.email.trim() || null,
            phone: c.phone.trim() || null,
          })),
      };
      const saved = await (base.current
        ? data(
            api.PATCH("/v1/orgs/{org_id}/clients/{client_id}", {
              params: {
                path: { org_id: org, client_id: base.current.id },
                header: { "if-match": ifMatch(base.current.version) },
              },
              body,
            }),
          )
        : data(
            api.POST("/v1/orgs/{org_id}/clients", {
              params: { path: { org_id: org }, header: { "idempotency-key": key } },
              body,
            }),
          ));
      await queries.invalidateQueries({ queryKey: ["clients", org] });
      onDone(saved);
    });
  };
  return (
    <form onSubmit={submit} className="stack">
      <Field label="Name" value={name} onChange={setName} maxLength={200} isRequired />
      <Find
        label="Currency"
        help="What this client pays in. Budgets and rates of its projects begin with it"
        value={currency}
        choices={CURRENCIES}
        onChange={setCurrency}
      />
      {contacts.map((c, i) => (
        <fieldset key={c.key} className="contact">
          <legend>Contact {i + 1}</legend>
          <Field
            label="Contact name"
            // Once is enough: every contact works the same
            {...(i === 0
              ? { help: "For your own address book. Adding someone here does not write to them" }
              : {})}
            value={c.name}
            onChange={(v) => set(c.key, { name: v })}
            maxLength={200}
            isRequired={Boolean(c.email || c.phone)}
          />
          <div className="pair">
            <Field
              label="Email"
              {...(i === 0
                ? {
                    help: "With an address, a project lead can invite them to a project with one press",
                  }
                : {})}
              type="email"
              value={c.email}
              onChange={(v) => set(c.key, { email: v })}
              maxLength={254}
            />
            <Field
              label="Phone"
              value={c.phone}
              onChange={(v) => set(c.key, { phone: v })}
              maxLength={40}
            />
          </div>
          <Button
            kind="quiet"
            aria-label={`Remove contact ${i + 1}`}
            onPress={() => setContacts(contacts.filter((x) => x.key !== c.key))}
          >
            Remove
          </Button>
        </fieldset>
      ))}
      {contacts.length < 50 && (
        <Button onPress={() => setContacts([...contacts, line(null)])}>Add a contact</Button>
      )}
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !name.trim() || !currency}>
        {client ? "Save" : "Add client"}
      </Button>
    </form>
  );
}
