/** Which organizations a person is in or may join, and what one asks for before it opens. */
import { data, newKey, type Offer, type Organization } from "@stratum/api-client";
import { Button, Field, Pick } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouter } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { AddMethods } from "./account.tsx";
import { useAction } from "./action.ts";
import { api, forget, meQuery, queries } from "./data.ts";
import { Page, Plate, Problem, Section, Sure } from "./parts.tsx";
import { methodsQuery, PasskeyButton, Prove } from "./prove.tsx";

export const ROLES = {
  owner: "Owner",
  administrator: "Administrator",
  member: "Member",
  guest: "Guest",
} as const;

export function useSignOut() {
  const navigate = useNavigate();
  return async () => {
    await api.POST("/v1/auth/sign-out");
    await navigate({ to: "/sign-in" });
    forget();
  };
}

export function Organizations() {
  const { data: me } = useSuspenseQuery(meQuery);
  return (
    <Page title="Your organizations">
      {me.offers.length > 0 && (
        <Section title="Waiting for you">
          <ul className="lines">
            {me.offers.map((o) => (
              <OfferLine key={o.org_id} offer={o} />
            ))}
          </ul>
        </Section>
      )}
      {me.organizations.length > 0 && (
        <Section title="Where you belong">
          <ul className="lines">
            {me.organizations.map((o) => (
              <Belongs key={o.id} org={o} me={me.user.id} />
            ))}
          </ul>
        </Section>
      )}
      <Section
        title="Start a new one"
        about="You become its owner. Colleagues can join after you invite them."
      >
        <NewOrganization />
      </Section>
    </Page>
  );
}

const HOW: Record<Offer["how"], string> = {
  invitation: "You were invited",
  automatic: "Open to your email domain",
  request: "Open to your email domain, after an administrator agrees",
  requested: "Waiting for an administrator to agree",
};

function OfferLine({ offer }: { offer: Offer }) {
  const navigate = useNavigate();
  const { busy, problem, run } = useAction();
  const join = async () => {
    const path = { org_id: offer.org_id };
    await api.POST("/v1/me/join/{org_id}", { params: { path } });
    await queries.invalidateQueries({ queryKey: ["me"] });
    if (offer.how !== "request") await navigate({ to: "/o/$org", params: { org: offer.org_id } });
  };
  return (
    <li>
      <div>
        <p className="line-title">{offer.name}</p>
        <p className="quiet">{HOW[offer.how]}</p>
        <Problem>{problem}</Problem>
      </div>
      {offer.how !== "requested" && (
        <Button
          aria-label={`${offer.how === "request" ? "Ask to join" : "Join"} ${offer.name}`}
          isDisabled={busy}
          onPress={() => void run(join)}
        >
          {offer.how === "request" ? "Ask to join" : "Join"}
        </Button>
      )}
    </li>
  );
}

function Belongs({ org, me }: { org: Organization; me: string }) {
  const [leaving, setLeaving] = useState(false);
  const leave = async () => {
    const path = { org_id: org.id, user_id: me };
    await api.DELETE("/v1/orgs/{org_id}/members/{user_id}", { params: { path } });
    await queries.invalidateQueries({ queryKey: ["me"] });
  };
  return (
    <li>
      <div>
        <Link to="/o/$org" params={{ org: org.id }} className="line-title">
          {org.name}
        </Link>
        <p className="quiet">{ROLES[org.role]}</p>
      </div>
      <Button kind="quiet" aria-label={`Leave ${org.name}`} onPress={() => setLeaving(true)}>
        Leave
      </Button>
      <Sure
        title={`Leave ${org.name}?`}
        button="Leave"
        isOpen={leaving}
        onClose={() => setLeaving(false)}
        onSure={leave}
      >
        <p>You lose access at once. Someone there has to invite you to come back.</p>
      </Sure>
    </li>
  );
}

function NewOrganization() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const made = await data(api.POST("/v1/orgs", { body: { name: name.trim() } }));
      await queries.invalidateQueries({ queryKey: ["me"] });
      await navigate({ to: "/o/$org", params: { org: made.id } });
    });
  };
  return (
    <form onSubmit={submit} className="stack">
      <Field label="Organization name" value={name} onChange={setName} maxLength={200} isRequired />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !name.trim()}>
        Create organization
      </Button>
    </form>
  );
}

/** A short code people can say out loud, taken from the name until they type their own. */
function codeFor(name: string): string {
  const words = name.toUpperCase().match(/[A-Z0-9]+/g) ?? [];
  const letters = words.length > 1 ? words.map((w) => w[0]).join("") : (words[0] ?? "");
  return letters.replace(/^[0-9]+/, "").slice(0, 4);
}

export function NewProject({ org }: { org: string }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [typed, setTyped] = useState<string | null>(null);
  const [visibility, setVisibility] = useState<"private" | "organization">("private");
  const { busy, problem, run } = useAction();
  const [key] = useState(newKey);
  const code = typed ?? codeFor(name);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const made = await data(
        api.POST("/v1/orgs/{org_id}/projects", {
          params: { path: { org_id: org }, header: { "idempotency-key": key } },
          body: { name: name.trim(), code, visibility },
        }),
      );
      await queries.invalidateQueries({ queryKey: ["projects", org] });
      await navigate({ to: "/o/$org/p/$project", params: { org, project: made.id } });
    });
  };
  const fits = /^[A-Z][A-Z0-9]{1,9}$/.test(code);
  return (
    <Page title="New project">
      <form onSubmit={submit} className="stack narrow">
        <Field label="Project name" value={name} onChange={setName} maxLength={200} isRequired />
        <Field
          label="Code"
          hint={`Tasks are numbered with it, like ${fits ? code : "WEB"}-1. 2 to 10 letters and numbers`}
          value={code}
          onChange={(v) => setTyped(v.toUpperCase())}
          maxLength={10}
          isCode
          isRequired
        />
        <Pick
          label="Who can see it"
          value={visibility}
          choices={[
            { id: "private", text: "Only people added to it" },
            { id: "organization", text: "Everyone in the organization" },
          ]}
          onChange={setVisibility}
        />
        <Problem>{problem}</Problem>
        <Button type="submit" kind="primary" isDisabled={busy || !name.trim() || !fits}>
          Create project
        </Button>
      </form>
    </Page>
  );
}

// --- what an organization asks for before it opens ---------------------------

export function Needs({ org }: { org: Organization }) {
  const router = useRouter();
  const again = async () => {
    await queries.invalidateQueries({ queryKey: ["me"] });
    await router.invalidate();
  };
  const elsewhere = (
    <p className="links">
      <Link to="/organizations">Your organizations</Link>
      <Link to="/account">Your account</Link>
    </p>
  );
  if (org.need === "second_factor") {
    return (
      <Plate title={`${org.name} asks for two factors`}>
        <SecondFactor onDone={again} />
        {elsewhere}
      </Plate>
    );
  }
  if (org.need === "sign_in_again") {
    return (
      <Plate title="Confirm it is you">
        <p>{org.name} asks for a fresh sign-in from time to time.</p>
        <Prove onDone={again} />
        {elsewhere}
      </Plate>
    );
  }
  return (
    <Plate title={org.need === "held" ? "Almost there" : `${org.name} is closed to you for now`}>
      <p>
        {org.need === "held"
          ? `We check some new organizations by hand. ${org.name} opens as soon as that is done.`
          : "Your sign-in was reset from another organization. An administrator here has to let" +
            " you back in."}
      </p>
      <Button onPress={() => void again()}>Check again</Button>
      {elsewhere}
    </Plate>
  );
}

function SecondFactor({ onDone }: { onDone: () => Promise<unknown> }) {
  const { data: methods } = useQuery(methodsQuery);
  const [code, setCode] = useState("");
  const { busy, problem, run } = useAction();
  if (!methods) return <p role="status">Loading your ways to sign in</p>;
  const has = new Set(methods.items.map((m) => m.kind));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await api.POST("/v1/me/second-factor", { body: { code } });
      await onDone();
    });
  };
  if (!has.has("passkey") && !has.has("totp")) {
    return (
      <>
        <p>
          How you signed in counts as one. Add a passkey or an authenticator app, and you can go on.
        </p>
        <AddMethods />
        <Button onPress={() => void onDone()}>Continue</Button>
      </>
    );
  }
  return (
    <>
      <p>One more check, and you are in.</p>
      {has.has("passkey") && <PasskeyButton confirm onDone={onDone} />}
      {has.has("totp") && (
        <form onSubmit={submit} className="stack">
          <Field
            label="Code"
            hint="From your authenticator app, or one of your recovery codes"
            autoComplete="one-time-code"
            value={code}
            onChange={setCode}
            isCode
            isRequired
          />
          <Problem>{problem}</Problem>
          <Button type="submit" isDisabled={busy}>
            Check code
          </Button>
        </form>
      )}
    </>
  );
}
