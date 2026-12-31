/** An organization's name, security rules and email domains. */
import {
  ApiError,
  type Domain,
  data,
  ifMatch,
  newKey,
  type OrganizationDetail,
} from "@stratum/api-client";
import { Button, Check, Field, Notice, Pick } from "@stratum/ui";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useAction } from "./action.ts";
import { AiSection } from "./ai-page.tsx";
import { Calendars } from "./calendars.tsx";
import { CloseIt } from "./closing.tsx";
import { api, organizationQuery, queries } from "./data.ts";
import { WholeExports } from "./exports.tsx";
import { Page, Problem, Section, Sure } from "./parts.tsx";
import { surely } from "./prove.tsx";
import { SsoSettings } from "./sso.tsx";
import { SupportAccess } from "./support.tsx";

const domainsQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["domains", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/domains", { params: { path: { org_id } } })),
  });

export function Settings({ org }: { org: string }) {
  const { data: detail } = useSuspenseQuery(organizationQuery(org));
  // A new version means new values, so the forms begin again from them
  return (
    <Page title="Organization settings">
      <Name key={`name ${detail.version}`} org={detail} />
      <Rules key={`rules ${detail.version}`} org={detail} />
      <NewProjects org={detail} />
      <Calendars org={org} />
      <Domains org={org} />
      <SsoSettings org={org} />
      <AiSection org={org} />
      <SupportAccess org={detail} />
      <WholeExports org={org} />
      <CloseIt org={org} />
    </Page>
  );
}

type Change = Partial<
  globalThis.Pick<
    OrganizationDetail,
    "name" | "require_second_factor" | "max_session_secs" | "members_create_projects"
  >
>;

async function save(org: OrganizationDetail, body: Change) {
  try {
    const after = await surely(() =>
      data(
        api.PATCH("/v1/orgs/{org_id}", {
          params: { path: { org_id: org.id }, header: { "if-match": ifMatch(org.version) } },
          body,
        }),
      ),
    );
    queries.setQueryData(organizationQuery(org.id).queryKey, after);
    await queries.invalidateQueries({ queryKey: ["me"] });
  } catch (e) {
    if (e instanceof ApiError && e.status === 412) {
      await queries.invalidateQueries({ queryKey: ["organization", org.id] });
    }
    throw e;
  }
}

function Name({ org }: { org: OrganizationDetail }) {
  const [name, setName] = useState(org.name);
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(() => save(org, { name: name.trim() }));
  };
  return (
    <Section title="Name">
      <form onSubmit={submit} className="stack">
        <Field
          label="Organization name"
          help="Members and clients see it, on screen and in emails"
          value={name}
          onChange={setName}
          maxLength={200}
        />
        <Problem>{problem}</Problem>
        <Button type="submit" isDisabled={busy || !name.trim() || name.trim() === org.name}>
          Save name
        </Button>
      </form>
    </Section>
  );
}

const HOUR = 3600;
const LENGTHS: Record<string, string> = {
  none: "No limit",
  [8 * HOUR]: "8 hours",
  [12 * HOUR]: "12 hours",
  [24 * HOUR]: "1 day",
  [7 * 24 * HOUR]: "7 days",
  [30 * 24 * HOUR]: "30 days",
};

function Rules({ org }: { org: OrganizationDetail }) {
  const now = String(org.max_session_secs ?? "none");
  const [strong, setStrong] = useState(org.require_second_factor);
  const [longest, setLongest] = useState(now);
  const { busy, problem, run } = useAction();
  const lengths = now in LENGTHS ? LENGTHS : { ...LENGTHS, [now]: `${Number(now) / HOUR} hours` };
  // Objects put number-like names first, so say the order: no limit leads
  const order = ["none", ...Object.keys(lengths).filter((k) => k !== "none")];
  return (
    <Section
      title="Security rules"
      about="They apply when someone opens this organization. Other organizations they belong to are not affected."
    >
      <Check isSelected={strong} onChange={setStrong}>
        Everyone signs in with two factors. A passkey counts as two. People without one are helped
        to set it up on their next visit
      </Check>
      <Pick
        label="Sign in again after"
        help="Counts from the last time someone proved it was them, also while they work"
        value={longest}
        choices={order.map((id) => ({ id, text: lengths[id] as string }))}
        onChange={setLongest}
      />
      <Problem>{problem}</Problem>
      <Button
        tip="They count at once, also for people who are working now"
        isDisabled={busy || (strong === org.require_second_factor && longest === now)}
        onPress={() =>
          void run(() =>
            save(org, {
              require_second_factor: strong,
              max_session_secs: longest === "none" ? null : Number(longest),
            }),
          )
        }
      >
        Save rules
      </Button>
    </Section>
  );
}

function NewProjects({ org }: { org: OrganizationDetail }) {
  const { busy, problem, run } = useAction();
  return (
    <Section title="New projects">
      <Check
        isSelected={org.members_create_projects}
        isDisabled={busy}
        onChange={(members_create_projects) =>
          void run(() => save(org, { members_create_projects }))
        }
      >
        Members can create projects. Otherwise only administrators can
      </Check>
      <Problem>{problem}</Problem>
    </Section>
  );
}

function Domains({ org }: { org: string }) {
  const { data: domains = [] } = useQuery(domainsQuery(org));
  const [name, setName] = useState("");
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const params = { path: { org_id: org }, header: { "idempotency-key": newKey() } };
      const body = { name: name.trim() };
      await surely(() => api.POST("/v1/orgs/{org_id}/domains", { params, body }));
      setName("");
      await queries.invalidateQueries({ queryKey: ["domains", org] });
    });
  };
  return (
    <Section
      title="Email domains"
      about="Prove that a domain is yours, and people with an address there can find this organization."
    >
      {domains.map((d) => (
        <DomainBlock key={`${d.id} ${d.version}`} org={org} domain={d} />
      ))}
      <form onSubmit={submit} className="stack">
        <Field
          label="Domain"
          hint="For example studio.com"
          value={name}
          onChange={setName}
          isRequired
        />
        <Problem>{problem}</Problem>
        <Button type="submit" tip="Next we show a record that proves it is yours" isDisabled={busy}>
          Add domain
        </Button>
      </form>
    </Section>
  );
}

const JOINING = {
  off: "Only by invitation",
  request: "Can ask to join",
  automatic: "Can join by themselves",
} as const;

function DomainBlock({ org, domain }: { org: string; domain: Domain }) {
  const { busy, problem, run } = useAction();
  const [going, setGoing] = useState(false);
  const path = { org_id: org, domain_id: domain.id };
  const reload = () => queries.invalidateQueries({ queryKey: ["domains", org] });
  const verify = async () => {
    await surely(() =>
      api.POST("/v1/orgs/{org_id}/domains/{domain_id}/verify", { params: { path } }),
    );
    await Promise.all([reload(), queries.invalidateQueries({ queryKey: ["single-sign-on", org] })]);
  };
  const change = async (joining: Domain["joining"]) => {
    try {
      await surely(() =>
        api.PATCH("/v1/orgs/{org_id}/domains/{domain_id}", {
          params: { path, header: { "if-match": ifMatch(domain.version) } },
          body: { joining },
        }),
      );
    } finally {
      await reload();
    }
  };
  return (
    <section className="domain" aria-label={domain.name}>
      <header>
        <h3>{domain.name}</h3>
        <span className="quiet">{domain.verified ? "Proven" : "Not proven yet"}</span>
        <Button kind="quiet" aria-label={`Remove ${domain.name}`} onPress={() => setGoing(true)}>
          Remove
        </Button>
      </header>
      {(!domain.verified || domain.failing_since) && (
        <>
          {domain.failing_since && (
            <Notice tone="problem">
              <p>The record is missing. Put it back, or people can no longer join this way.</p>
            </Notice>
          )}
          <p>Add this TXT record where you manage the domain. It can take an hour to show.</p>
          <dl className="record">
            <dt>Name</dt>
            <dd className="code">{domain.record_name}</dd>
            <dt>Value</dt>
            <dd className="code">{domain.record_value}</dd>
          </dl>
          <Button
            isDisabled={busy}
            tip="Looks it up now. Keep the record afterwards, we check it every week"
            onPress={() => void run(verify)}
          >
            Check the record
          </Button>
        </>
      )}
      {domain.verified && (
        <Pick
          label={`People with an address at ${domain.name}`}
          help="Whoever joins becomes a member and takes a place in your plan"
          value={domain.joining}
          choices={(Object.keys(JOINING) as Domain["joining"][]).map((id) => ({
            id,
            text: JOINING[id],
          }))}
          onChange={(joining) => void run(() => change(joining))}
          isDisabled={busy}
        />
      )}
      <Problem>{problem}</Problem>
      <Sure
        title={`Remove ${domain.name}?`}
        button="Remove"
        isOpen={going}
        onClose={() => setGoing(false)}
        onSure={async () => {
          await surely(() =>
            api.DELETE("/v1/orgs/{org_id}/domains/{domain_id}", { params: { path } }),
          );
          await reload();
        }}
      >
        <p>People already here stay. Nobody new can join through this domain.</p>
      </Sure>
    </section>
  );
}
