/** Which organizations a person is in or may join, and what one asks for before it opens. */
import { data, type Offer, type Organization } from "@stratum/api-client";
import { Button, Field } from "@stratum/ui";
import { Mark } from "@stratum/ui/art";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouter } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { AddMethods } from "./account.tsx";
import { useAction } from "./action.ts";
import { BeingClosed } from "./closing.tsx";
import { api, forget, meQuery, queries } from "./data.ts";
import { StillPaying } from "./our-plan.tsx";
import { Page, Plate, Problem, Section, Sure } from "./parts.tsx";
import { CodeForm, methodsQuery, PasskeyButton, Prove } from "./prove.tsx";
import { NeedsSso } from "./sso.tsx";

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
          <ul className="org-cards">
            {me.offers.map((o) => (
              <OfferLine key={o.org_id} offer={o} />
            ))}
          </ul>
        </Section>
      )}
      {me.organizations.length > 0 && (
        <Section title="Where you belong">
          <ul className="org-cards">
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
    <li className="org-card">
      <div className="member-lead">
        <Mark size={26} />
        <div>
          <p className="line-title">{offer.name}</p>
          <p className="quiet">{HOW[offer.how]}</p>
          <Problem>{problem}</Problem>
        </div>
      </div>
      {offer.how !== "requested" && (
        <Button
          aria-label={`${offer.how === "request" ? "Ask to join" : "Join"} ${offer.name}`}
          isDisabled={busy}
          tip={
            offer.how === "request"
              ? "An administrator decides. You get an email when they let you in"
              : "You are in at once, and can leave again later"
          }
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
    <li className="org-card">
      <div className="member-lead">
        <Mark size={26} />
        <div>
          <Link to="/o/$org" params={{ org: org.id }} className="line-title">
            {org.name}
          </Link>
          <p className="quiet">{ROLES[org.role]}</p>
        </div>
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
        <p>
          You lose access at once. Your open tasks are left without an owner, for the project leads
          to give to someone else. Someone there has to invite you to come back.
        </p>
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
      <Field
        label="Organization name"
        help="Members and clients see it. An owner or administrator can change it later"
        value={name}
        onChange={setName}
        maxLength={200}
        isRequired
      />
      <Problem>{problem}</Problem>
      <Button type="submit" kind="primary" isDisabled={busy || !name.trim()}>
        Create organization
      </Button>
    </form>
  );
}

// --- what an organization asks for before it opens ---------------------------

const CLOSED: Record<string, { title: (name: string) => string; why: (name: string) => string }> = {
  held: {
    title: () => "Almost there",
    why: (name) =>
      `We check some new organizations by hand. ${name} opens as soon as that is done.`,
  },
  suspended: {
    title: (name) => `${name} is closed for now`,
    why: () => "Nothing was deleted. We wrote to its owners about why, and what they can do.",
  },
  locked: {
    title: (name) => `${name} is closed to you for now`,
    why: () =>
      "Your sign-in was reset from another organization. An administrator here has to let you" +
      " back in.",
  },
};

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
      <Plate title={`${org.name} asks for two factors`} stage="key" scene="security">
        <SecondFactor onDone={again} />
        {elsewhere}
      </Plate>
    );
  }
  if (org.need === "single_sign_on") {
    return (
      <Plate title={`Sign in through ${org.name}`} stage="key" scene="security">
        <NeedsSso org={org.id} name={org.name} />
        {elsewhere}
      </Plate>
    );
  }
  if (org.need === "sign_in_again") {
    return (
      <Plate title="Confirm it is you" stage="key" scene="security">
        <p>{org.name} asks for a fresh sign-in of your own.</p>
        <Prove onDone={again} />
        {elsewhere}
      </Plate>
    );
  }
  if (org.need === "closing") return <BeingClosed org={org} onOpen={again} />;
  return (
    <Plate
      title={CLOSED[org.need ?? ""]?.title(org.name) ?? `${org.name} is closed to you`}
      {...(org.need === "held" ? {} : { scene: "plan-ended" as const })}
    >
      <p>{CLOSED[org.need ?? ""]?.why(org.name) ?? "Try again later."}</p>
      <Button onPress={() => void again()}>Check again</Button>
      {org.need === "suspended" && org.role === "owner" && <StillPaying org={org.id} />}
      {elsewhere}
    </Plate>
  );
}

function SecondFactor({ onDone }: { onDone: () => Promise<unknown> }) {
  const { data: methods } = useQuery(methodsQuery);
  if (!methods) return <p role="status">Loading your ways to sign in</p>;
  const has = new Set(methods.items.map((m) => m.kind));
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
      {has.has("totp") && <CodeForm onDone={onDone} />}
    </>
  );
}
