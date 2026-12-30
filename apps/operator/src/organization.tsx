import { ApiError, ifMatch } from "@stratum/api-client";
import type { Detail, Owner } from "@stratum/api-client/console";
import { Button, DateInput, Field, Pick } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { OrgAi } from "./ai.tsx";
import { Content } from "./content.tsx";
import { api, organizationQuery, queries } from "./data.ts";
import { Lines } from "./log.tsx";
import { Because, Page, Section, when } from "./parts.tsx";
import { PLANS, StatusWord, size } from "./words.tsx";

export function Organization({ id }: { id: string }) {
  const { data: org, error } = useQuery(organizationQuery(id));
  if (!org) {
    return (
      <Page title="Organization">
        <div className="pane">
          {error ? (
            <p role="alert">
              {error instanceof ApiError && error.status === 404
                ? "There is no such organization."
                : "The server did not answer."}
            </p>
          ) : (
            <p role="status">Loading</p>
          )}
        </div>
      </Page>
    );
  }
  const leads = org.status === "held" || org.status === "suspended";
  const inlineDecide = org.status === "active";
  return (
    <Page title={org.name} mark={<StatusWord status={org.status} />}>
      {leads && <Decide org={org} />}
      <Section title="What it is">
        <dl className="facts">
          <Fact name="Id">
            <span className="code">{org.id}</span>
          </Fact>
          <Fact name="Since">{when(org.created_at)}</Fact>
          <Fact name="People">{org.people}</Fact>
          <Fact name="Clients">{org.guests}</Fact>
          <Fact name="Files">{size(org.stored)}</Fact>
          <Fact name="Domains">{org.domains.join(", ") || "None"}</Fact>
          <Fact name="Single sign-on">{org.single_sign_on ? "On" : "Off"}</Fact>
          <Fact name="Two factors for everyone">{org.second_factor ? "Yes" : "No"}</Fact>
        </dl>
        {inlineDecide && <Decide org={org} inline />}
      </Section>
      {!leads && !inlineDecide && <Decide org={org} />}
      <Section title="Owners">
        <ul className="lines">
          {org.owners.map((o) => (
            <OwnerLine key={o.id} org={org} owner={o} />
          ))}
        </ul>
      </Section>
      <Limits key={org.version} org={org} />
      <OrgAi org={org} />
      <Content org={org} />
      <Section title="What operators did here">
        <Lines lines={org.done} />
      </Section>
    </Page>
  );
}

const Fact = ({ name, children }: { name: string; children: ReactNode }) => (
  <div>
    <dt>{name}</dt>
    <dd>{children}</dd>
  </div>
);

const reload = async (id: string) => {
  await Promise.all([
    queries.invalidateQueries({ queryKey: ["organization", id] }),
    queries.invalidateQueries({ queryKey: ["organizations"] }),
    queries.invalidateQueries({ queryKey: ["log"] }),
  ]);
};

const WHY_HELD: Record<string, string> = {
  disposable_email: "It was made with an email address that is thrown away after use.",
  many_from_person: "The same person made several organizations in a short time.",
  many_from_network: "Several were made from the same network in a short time.",
};

function Decide({ org, inline = false }: { org: Detail; inline?: boolean }) {
  const [doing, setDoing] = useState<"approve" | "refuse" | "suspend" | "reopen" | null>(null);
  const params = { path: { org_id: org.id } };
  const close = () => setDoing(null);
  const after = () => reload(org.id);
  if (org.status === "closed") {
    return (
      <div className="pane">
        <p>It was refused. Nobody can open it.</p>
      </div>
    );
  }
  if (org.status === "closing") {
    return (
      <div className="pane">
        <p>An owner closed it. It is deleted 30 days later, and an owner can take that back.</p>
      </div>
    );
  }
  return (
    <div
      className={inline ? "stack" : "pane stack"}
      data-tone={org.status === "suspended" ? "danger" : undefined}
    >
      {org.status === "held" && (
        <p>{WHY_HELD[org.held_reason ?? ""] ?? `It waits because of: ${org.held_reason}.`}</p>
      )}
      <div className="row">
        {org.status === "held" && (
          <>
            <Button
              kind="primary"
              tip="Opens it at once. We ask for a reason first"
              onPress={() => setDoing("approve")}
            >
              Approve
            </Button>
            <Button
              tip="It disappears for whoever made it. Cannot be taken back"
              onPress={() => setDoing("refuse")}
            >
              Refuse
            </Button>
          </>
        )}
        {org.status === "active" && (
          <Button
            tip="Closes it for everyone in it. Nothing is deleted"
            onPress={() => setDoing("suspend")}
          >
            Suspend
          </Button>
        )}
        {org.status === "suspended" && (
          <Button
            kind="primary"
            tip="Everyone gets back in, and its owners get an email"
            onPress={() => setDoing("reopen")}
          >
            Open again
          </Button>
        )}
      </div>
      <Because
        title={`Approve ${org.name}?`}
        button="Approve"
        isOpen={doing === "approve"}
        onClose={close}
        onSure={async (reason) => {
          await api.POST("/api/organizations/{org_id}/approve", { params, body: { reason } });
          await after();
        }}
      >
        <p>It opens at once, and whoever made it gets an email.</p>
      </Because>
      <Because
        title={`Refuse ${org.name}?`}
        button="Refuse"
        isOpen={doing === "refuse"}
        onClose={close}
        onSure={async (reason) => {
          await api.POST("/api/organizations/{org_id}/refuse", { params, body: { reason } });
          await after();
        }}
      >
        <p>It disappears for whoever made it. This cannot be taken back.</p>
      </Because>
      <Because
        title={`Suspend ${org.name}?`}
        button="Suspend"
        tell="They get this in an email, with the address of support"
        isOpen={doing === "suspend"}
        onClose={close}
        onSure={async (reason, tell) => {
          await api.POST("/api/organizations/{org_id}/suspend", {
            params,
            body: { reason, tell },
          });
          await after();
        }}
      >
        <p>
          It closes for all {org.people + org.guests} people in it, at once. Nothing is deleted, and
          its subscription goes on until you stop it in Stripe.
        </p>
      </Because>
      <Because
        title={`Open ${org.name} again?`}
        button="Open again"
        isOpen={doing === "reopen"}
        onClose={close}
        onSure={async (reason) => {
          await api.POST("/api/organizations/{org_id}/reopen", { params, body: { reason } });
          await after();
        }}
      >
        <p>Everyone gets back in, and its owners get an email.</p>
      </Because>
    </div>
  );
}

function OwnerLine({ org, owner }: { org: Detail; owner: Owner }) {
  const [doing, setDoing] = useState<"reset" | "unlock" | null>(null);
  const params = { path: { org_id: org.id } };
  return (
    <li>
      <div>
        <p className="line-title">{owner.name}</p>
        <p className="quiet">{owner.email}</p>
      </div>
      <div className="row">
        <Button
          kind="quiet"
          aria-label={`Send a way back in to ${owner.name}`}
          tip="For an owner who lost every way to sign in. Emails a link for 24 hours"
          onPress={() => setDoing("reset")}
        >
          Send a way back in
        </Button>
        <Button
          kind="quiet"
          aria-label={`Unlock ${owner.name}`}
          tip="Only needed after another organization reset their sign-in"
          onPress={() => setDoing("unlock")}
        >
          Unlock
        </Button>
      </div>
      <Because
        title={`Send ${owner.name} a way back in?`}
        button="Send it"
        isOpen={doing === "reset"}
        onClose={() => setDoing(null)}
        onSure={async (reason) => {
          const body = { reason, user_id: owner.id };
          await api.POST("/api/organizations/{org_id}/reset", { params, body });
          await reload(org.id);
        }}
      >
        <p>
          First make sure who they are, by a route that is not this email address. The link goes to{" "}
          {owner.email} and works for 24 hours. All their old ways to sign in end when they use it.
        </p>
      </Because>
      <Because
        title={`Unlock ${owner.name}?`}
        button="Unlock"
        isOpen={doing === "unlock"}
        onClose={() => setDoing(null)}
        onSure={async (reason) => {
          const body = { reason, user_id: owner.id };
          await api.POST("/api/organizations/{org_id}/unlock", { params, body });
          await reload(org.id);
        }}
      >
        <p>
          Another organization reset their sign-in, so this one stays closed to them. First make
          sure who they are.
        </p>
      </Because>
    </li>
  );
}

const GB = 1e9;
type Plan = Detail["plan"];
/** Nothing, or a whole number. */
const whole = (s: string) =>
  s.trim() === "" ? null : /^\d{1,9}$/.test(s.trim()) ? +s : Number.NaN;

function Limits({ org }: { org: Detail }) {
  const was = org.limits;
  const [plan, setPlan] = useState<Plan>(org.plan);
  const [ends, setEnds] = useState<string | null>(org.ends_at?.slice(0, 10) ?? null);
  const [people, setPeople] = useState(String(was.people ?? ""));
  const [guests, setGuests] = useState(String(was.guests ?? ""));
  const [storage, setStorage] = useState(was.storage ? String(Math.round(was.storage / GB)) : "");
  const [asking, setAsking] = useState(false);
  const paid = plan === "team" || plan === "business";
  const typed = { people: whole(people), guests: whole(guests), storage: whole(storage) };
  const wrong = Object.values(typed).some(Number.isNaN);
  const limits: Record<string, number> = {};
  if (typed.people !== null) limits.people = typed.people;
  if (typed.guests !== null) limits.guests = typed.guests;
  if (typed.storage !== null) limits.storage = typed.storage * GB;
  const choices = [...new Set<Plan>([org.plan, "trial", "enterprise"])];
  const sameDay = ends === (org.ends_at?.slice(0, 10) ?? null);
  return (
    <Section title="Plan and limits">
      <div className="pair">
        <Pick
          label="Plan"
          value={plan}
          choices={choices.map((id) => ({ id, text: PLANS[id] ?? id }))}
          onChange={setPlan}
        />
        {!paid && <DateInput label="Ends on" value={ends} onChange={setEnds} />}
      </div>
      {paid && <p className="quiet">When it ends follows its subscription.</p>}
      <div className="trio">
        <Field label="People" value={people} onChange={setPeople} hint="Empty: as in the plan" />
        <Field label="Clients" value={guests} onChange={setGuests} hint="Empty: as in the plan" />
        <Field
          label="Files in GB"
          value={storage}
          onChange={setStorage}
          hint="Empty: as in the plan"
        />
      </div>
      {wrong && <p role="alert">Limits are whole numbers.</p>}
      <Button
        tip="Counts at once. We ask for a reason first"
        isDisabled={wrong || (plan === "trial" && !ends)}
        onPress={() => setAsking(true)}
      >
        Save plan and limits
      </Button>
      <Because
        title="Change plan and limits?"
        button="Save"
        isOpen={asking}
        onClose={() => setAsking(false)}
        onSure={async (reason) => {
          const ends_at = sameDay || paid ? org.ends_at : ends ? `${ends}T23:59:59Z` : null;
          try {
            await api.PUT("/api/organizations/{org_id}/limits", {
              params: { path: { org_id: org.id }, header: { "if-match": ifMatch(org.version) } },
              body: { reason, plan, ends_at, limits },
            });
          } finally {
            await reload(org.id);
          }
        }}
      >
        <p>
          {plan === "enterprise"
            ? "What Stripe says about a subscription no longer changes its plan."
            : "It counts at once. Nothing that is there goes away when it is over a limit."}
        </p>
      </Because>
    </Section>
  );
}
