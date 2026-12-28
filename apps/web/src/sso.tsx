/** Coming in through an organization's own sign-in system, and connecting one. */
import { data, ifMatch, type SingleSignOn } from "@stratum/api-client";
import { Area, Button, Check, type Choice, Field, Notice, Pick } from "@stratum/ui";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useSearch } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { problemIn, useAction } from "./action.ts";
import { api, meQuery, queries } from "./data.ts";
import { Plate, Problem, Section, Sure, when } from "./parts.tsx";
import { SsoButton, surely } from "./prove.tsx";
import { ownPage } from "./session.ts";

/** From the sign-in page: whoever answers for this address takes it from there. */
export function FindSso() {
  const { back } = useSearch({ from: "/single-sign-on" });
  const [email, setEmail] = useState("");
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const body = { email: email.trim(), back: ownPage(back) };
      location.assign((await data(api.POST("/v1/auth/sso", { body }))).url);
      await new Promise(() => {}); // Stay busy until the page has gone
    });
  };
  return (
    <Plate title="Sign in through your company" stage="key" announce={false}>
      <p>If your organization connected its own sign-in, your work email leads there.</p>
      <form onSubmit={submit} className="stack">
        <Field
          label="Work email"
          help="We use the part after the @ to find the sign-in system of your organization"
          type="email"
          autoComplete="email"
          value={email}
          onChange={setEmail}
          isRequired
        />
        <Problem>{problem}</Problem>
        <Button type="submit" kind="primary" isDisabled={busy}>
          Continue
        </Button>
      </form>
      <p className="links">
        <Link to="/sign-in" search={back ? { back } : {}}>
          Sign in another way
        </Link>
      </p>
    </Plate>
  );
}

const ssoQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["single-sign-on", org_id],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/single-sign-on", { params: { path: { org_id } } })),
  });

export function SsoSettings({ org }: { org: string }) {
  const { data: found } = useQuery(ssoQuery(org));
  const { data: me } = useSuspenseQuery(meQuery);
  // What came back from trying it
  const { problem } = useSearch({ strict: false }) as { problem?: string };
  const owner = me.organizations.find((o) => o.id === org)?.role === "owner";
  return (
    <Section
      title="Single sign-on"
      about="Members sign in with the account your company gave them, such as Okta, Entra ID or Google Workspace. Whoever runs that system decides who gets in here, so only owners can connect it."
    >
      <Problem>{problemIn(problem)}</Problem>
      {!found ? (
        <p role="status">Loading</p>
      ) : (
        <Connected
          key={`${found.connection?.version} ${found.connection?.tested_at}`}
          org={org}
          found={found}
          owner={owner}
        />
      )}
    </Section>
  );
}

function Connected({ org, found, owner }: { org: string; found: SingleSignOn; owner: boolean }) {
  const { connection: now, domains } = found;
  const [changing, setChanging] = useState(false);
  const [going, setGoing] = useState(false);
  const { busy, problem, run } = useAction();
  const path = { org_id: org };
  const keep = async (after: SingleSignOn) => {
    queries.setQueryData(ssoQuery(org).queryKey, after);
    await Promise.all([
      queries.invalidateQueries({ queryKey: ["organization", org] }),
      queries.invalidateQueries({ queryKey: ["me"] }),
    ]);
  };
  const reload = () => queries.invalidateQueries({ queryKey: ["single-sign-on", org] });

  if (!owner)
    return (
      <p>
        {now?.tested_at
          ? `Connected to ${hostOf(now.issuer)}. ${now.required ? "Members must use it." : "Members can use it."}`
          : "Not connected."}{" "}
        An owner can change this.
      </p>
    );
  if (domains.length === 0 && !now)
    return <p>First prove an email domain above. It says whose accounts count here.</p>;
  if (!now || changing)
    return (
      <System
        org={org}
        found={found}
        onDone={async (after) => {
          await keep(after);
          setChanging(false);
        }}
        onCancel={now ? () => setChanging(false) : null}
      />
    );

  const endsSoon =
    now.certificate_until !== null &&
    Date.parse(now.certificate_until) < Date.now() + 30 * 24 * 60 * 60_000;
  const change = (body: { required?: boolean; adds_people?: boolean }) =>
    void run(async () => {
      try {
        const header = { "if-match": ifMatch(now.version) };
        await keep(
          await surely(() =>
            data(api.PATCH("/v1/orgs/{org_id}/single-sign-on", { params: { path, header }, body })),
          ),
        );
      } catch (e) {
        await reload();
        throw e;
      }
    });
  const tryIt = () =>
    run(async () => {
      const { url } = await surely(() =>
        data(api.POST("/v1/orgs/{org_id}/single-sign-on/test", { params: { path } })),
      );
      location.assign(url);
      await new Promise(() => {});
    });
  return (
    <>
      <dl className="record">
        <dt>System</dt>
        <dd className="code">{now.issuer}</dd>
        {now.kind === "oidc" && (
          <>
            <dt>Client ID</dt>
            <dd className="code">{now.client_id}</dd>
          </>
        )}
        {now.certificate_until && (
          <>
            <dt>Certificate</dt>
            <dd>
              {endsSoon ? "Ends" : "Until"} {when(now.certificate_until)}
            </dd>
          </>
        )}
        <dt>For</dt>
        <dd>{domains.map((d) => `@${d}`).join(", ") || "No proven domain"}</dd>
        <dt>Tried</dt>
        <dd>
          {now.tested_at ? (
            <>
              {when(now.tested_at)}
              {now.tested_as && ` as ${now.tested_as}`}
            </>
          ) : (
            "Not yet"
          )}
        </dd>
      </dl>
      {endsSoon && (
        <Notice tone="problem">
          <p>
            Its certificate ends soon. Once the system over there has a new one, load its metadata
            again under Change system.
          </p>
        </Notice>
      )}
      {!now.tested_at && (
        <Notice>
          <p>Try it once yourself. Until that works, nobody else can use it.</p>
        </Notice>
      )}
      <div className="row">
        <Button
          kind={now.tested_at ? "plain" : "primary"}
          isDisabled={busy}
          tip="Signs you in over there once and comes back here with the result"
          onPress={() => void tryIt()}
        >
          {now.tested_at ? "Try it again" : "Try it"}
        </Button>
        <Button
          isDisabled={busy}
          tip="Also for a new secret or certificate of the system you have now"
          onPress={() => setChanging(true)}
        >
          Change system
        </Button>
        <Button
          kind="quiet"
          tip="Members then sign in their own way again"
          onPress={() => setGoing(true)}
        >
          Remove
        </Button>
      </div>
      {now.tested_at && (
        <>
          <Check
            help="Without this they need an invitation first. Someone you removed always needs one"
            isSelected={now.adds_people}
            isDisabled={busy}
            onChange={(adds_people) => change({ adds_people })}
          >
            New people at your domains become members when they first come in this way
          </Check>
          <Check
            isSelected={now.required}
            isDisabled={busy}
            onChange={(required) => change({ required })}
          >
            Members must sign in this way. Owners keep their own way in, so a fault over there locks
            nobody out for good. Clients are not affected
          </Check>
        </>
      )}
      <Problem>{problem}</Problem>
      <Sure
        title="Remove single sign-on?"
        button="Remove"
        isOpen={going}
        onClose={() => setGoing(false)}
        onSure={async () => {
          await surely(() => api.DELETE("/v1/orgs/{org_id}/single-sign-on", { params: { path } }));
          await Promise.all([reload(), queries.invalidateQueries({ queryKey: ["me"] })]);
        }}
      >
        <p>
          Whoever only came in this way is asked to set up a passkey or password, by a link to their
          email.
        </p>
      </Sure>
    </>
  );
}

const hostOf = (address: string) => (URL.canParse(address) ? new URL(address).host : address);

interface SystemProps {
  org: string;
  found: SingleSignOn;
  onDone: (after: SingleSignOn) => Promise<unknown>;
  onCancel: (() => void) | null;
}

type Kind = "oidc" | "saml";
const KINDS: Choice<Kind>[] = [
  { id: "oidc", text: "OpenID Connect" },
  { id: "saml", text: "SAML" },
];

function System(props: SystemProps) {
  const { connection: now, saml } = props.found;
  const [kind, setKind] = useState<Kind>(now?.kind ?? "oidc");
  return (
    <div className="stack">
      {saml && (
        <Pick
          label="It works with"
          help="The language of your sign-in system. Its own settings say which it speaks"
          value={kind}
          choices={KINDS}
          onChange={(k) => setKind(k)}
        />
      )}
      {kind === "saml" && saml ? <Saml {...props} to={saml} /> : <OpenId {...props} />}
    </div>
  );
}

function StartsOver() {
  return (
    <Notice tone="problem">
      <p>
        Another system has to be tried again. Until then members sign in their own way, also if they
        had to use this one.
      </p>
    </Notice>
  );
}

function SaveOrNot({ busy, onCancel }: { busy: boolean; onCancel: (() => void) | null }) {
  return (
    <div className="row">
      <Button type="submit" kind="primary" isDisabled={busy}>
        Save
      </Button>
      {onCancel && (
        <Button kind="quiet" onPress={onCancel}>
          Cancel
        </Button>
      )}
    </div>
  );
}

function Saml({
  org,
  found,
  onDone,
  onCancel,
  to,
}: SystemProps & { to: NonNullable<SingleSignOn["saml"]> }) {
  const now = found.connection;
  const [metadata, setMetadata] = useState("");
  const { busy, problem, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const header = { "if-match": ifMatch(now?.version ?? 0) };
      const given = metadata.trim();
      const body = given.startsWith("<") ? { metadata: given } : { metadata_url: given };
      await onDone(
        await surely(() =>
          data(
            api.PUT("/v1/orgs/{org_id}/single-sign-on/saml", {
              params: { path: { org_id: org }, header },
              body,
            }),
          ),
        ),
      );
    });
  };
  return (
    <form onSubmit={submit} className="stack">
      <p>
        Over there, make a SAML application with these two addresses, or give it{" "}
        <a href={to.metadata_url} target="_blank" rel="noreferrer">
          our metadata
        </a>
        . Have it send each person’s email, first name and last name.
      </p>
      <dl className="record">
        <dt>Answers go to (ACS URL)</dt>
        <dd className="code">{to.acs_url}</dd>
        <dt>Audience (entity ID)</dt>
        <dd className="code">{to.entity_id}</dd>
      </dl>
      <Area
        label="Its metadata"
        hint="The address it is found at, or the XML itself. An address is read once, now, so load it again when the certificate changes"
        rows={5}
        value={metadata}
        onChange={setMetadata}
        isRequired
      />
      {now?.tested_at && (
        <p>
          If it is the system you have now, only its certificate changes. Another one has to be
          tried again, and until then members sign in their own way.
        </p>
      )}
      <Problem>{problem}</Problem>
      <SaveOrNot busy={busy} onCancel={onCancel} />
    </form>
  );
}

function OpenId({ org, found, onDone, onCancel }: SystemProps) {
  const now = found.connection?.kind === "oidc" ? found.connection : null;
  const version = found.connection?.version ?? 0;
  const [issuer, setIssuer] = useState(now?.issuer ?? "");
  const [client, setClient] = useState(now?.client_id ?? "");
  const [secret, setSecret] = useState("");
  const { busy, problem, run } = useAction();
  const other = now && (issuer.trim() !== now.issuer || client.trim() !== now.client_id);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const header = { "if-match": ifMatch(version) };
      const body = {
        issuer: issuer.trim(),
        client_id: client.trim(),
        client_secret: secret.trim() || null,
      };
      await onDone(
        await surely(() =>
          data(
            api.PUT("/v1/orgs/{org_id}/single-sign-on", {
              params: { path: { org_id: org }, header },
              body,
            }),
          ),
        ),
      );
    });
  };
  return (
    <form onSubmit={submit} className="stack">
      <p>
        Over there, make a web application that signs in with OpenID Connect. Give it this redirect
        address, then copy what it shows you to here.
      </p>
      <dl className="record">
        <dt>Redirect</dt>
        <dd className="code">{found.redirect_url}</dd>
      </dl>
      <Field
        label="Issuer address"
        hint="For example https://studio.okta.com"
        value={issuer}
        onChange={setIssuer}
        isRequired
      />
      <Field
        label="Client ID"
        help="The other system shows it for the application you made there"
        value={client}
        onChange={setClient}
        isRequired
      />
      <Field
        label="Client secret"
        type="password"
        autoComplete="off"
        hint={now && !other ? "Leave it empty to keep the one there is" : "Kept encrypted"}
        value={secret}
        onChange={setSecret}
        isRequired={!now || Boolean(other)}
      />
      {(!now || other) && found.connection?.tested_at && <StartsOver />}
      <Problem>{problem}</Problem>
      <SaveOrNot busy={busy} onCancel={onCancel} />
    </form>
  );
}

/** For an organization that opens only this way. */
export function NeedsSso({ org, name }: { org: string; name: string }) {
  const { problem } = useSearch({ strict: false }) as { problem?: string };
  return (
    <>
      <p>{name} asks its members to come in through its own sign-in.</p>
      <Problem>{problemIn(problem)}</Problem>
      <SsoButton org={org} name={name} kind="primary" />
    </>
  );
}
