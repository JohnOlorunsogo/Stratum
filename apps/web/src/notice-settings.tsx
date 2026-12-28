/** How someone wants to hear of things: where, for which projects, and when. */
import type { PreferencesView } from "@stratum/api-client";
import { CLIENT_KINDS, NOTICE_KINDS } from "@stratum/shared/notice-words";
import { Button, Check, Find, TimeInput } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useAction } from "./action.ts";
import { everyProjectQuery, meQuery } from "./data.ts";
import { forgetForProject, preferencesQuery, saveForProject, savePreferences } from "./notices.ts";
import { Page, Problem, Section } from "./parts.tsx";

type Kinds = PreferencesView["kinds"];

export function NoticeSettings({ org }: { org: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const isClient = me.organizations.find((o) => o.id === org)?.role === "guest";
  const { data: now } = useSuspenseQuery(preferencesQuery(org));
  return (
    <Page title="Notification settings">
      <p className="page-back">
        <Link to="/o/$org/notifications" params={{ org }}>
          Back to notifications
        </Link>
      </p>
      <Section
        title="What you hear of"
        about={
          isClient
            ? "You are never told of what you did yourself."
            : "For all projects, unless you choose something else for one below. You are never told of what you did yourself."
        }
      >
        <Ways
          kinds={now.kinds}
          rows={isClient ? CLIENT_KINDS : NOTICE_KINDS}
          onSave={(kinds) => savePreferences(org, now, { kinds })}
        />
      </Section>
      {!isClient && <OwnProjects org={org} now={now} />}
      <Times key={now.version} org={org} now={now} />
    </Page>
  );
}

interface WaysProps {
  kinds: Kinds;
  rows?: typeof NOTICE_KINDS;
  /** Gets all of them, with the one that changed. */
  onSave: (kinds: Kinds) => Promise<void>;
}

function Ways({ kinds, rows = NOTICE_KINDS, onSave }: WaysProps) {
  const { busy, problem, run } = useAction();
  return (
    <>
      <ul className="lines notice-ways">
        {rows.map(({ id, text }) => {
          const ways = kinds[id];
          if (!ways) return null;
          const set = (change: Partial<typeof ways>) =>
            void run(() => onSave({ ...kinds, [id]: { ...ways, ...change } }));
          return (
            <li key={id}>
              <span>{text}</span>
              <Check
                isSelected={ways.app}
                isDisabled={busy}
                onChange={(app) => set({ app })}
                aria-label={`In the app: ${text}`}
              >
                In the app
              </Check>
              <Check
                isSelected={ways.email}
                isDisabled={busy}
                onChange={(email) => set({ email })}
                aria-label={`Email: ${text}`}
              >
                Email
              </Check>
              <Check
                isSelected={ways.push}
                isDisabled={busy}
                onChange={(push) => set({ push })}
                aria-label={`Phone: ${text}`}
              >
                Phone
              </Check>
            </li>
          );
        })}
      </ul>
      <Problem>{problem}</Problem>
    </>
  );
}

function OwnProjects({ org, now }: { org: string; now: PreferencesView }) {
  const { data: projects } = useQuery(everyProjectQuery(org));
  const { busy, problem, run } = useAction();
  const chosen = new Set(now.projects.map((p) => p.project_id));
  const others = (projects ?? []).filter((p) => !chosen.has(p.id));
  return (
    <Section title="Projects that differ" about="Hear more or less of a single project.">
      {now.projects.map((p) => (
        <section key={p.project_id} className="stack" aria-label={p.name}>
          <h3>
            <span className="code">{p.code}</span> {p.name}
          </h3>
          <Ways kinds={p.kinds} onSave={(kinds) => saveForProject(org, p.project_id, kinds)} />
          <Button
            kind="quiet"
            isDisabled={busy}
            onPress={() => void run(() => forgetForProject(org, p.project_id))}
            aria-label={`Same as all projects: ${p.name}`}
            tip="Forgets what you chose for this project"
          >
            Same as all projects
          </Button>
        </section>
      ))}
      <Find
        // Empty again once a project is picked
        key={now.projects.length}
        label="Choose for a project"
        help="It begins with what you chose for all projects. Then tick what should differ"
        value={null}
        choices={others.map((p) => ({ id: p.id, text: `${p.code} ${p.name}` }))}
        onChange={(id) => id && void run(() => saveForProject(org, id, now.kinds))}
        isDisabled={busy || others.length === 0}
      />
      <Problem>{problem}</Problem>
    </Section>
  );
}

/** "20:00:00", as the server says it, for a field that shows "20:00" */
const minutes = (at: string | null) => at?.slice(0, 5) ?? null;
const ZONES = Intl.supportedValuesOf("timeZone");

function Times({ org, now }: { org: string; now: PreferencesView }) {
  const [zone, setZone] = useState<string | null>(now.zone);
  const [quiet, setQuiet] = useState(now.quiet_from !== null);
  const [from, setFrom] = useState(minutes(now.quiet_from) ?? "19:00");
  const [to, setTo] = useState(minutes(now.quiet_to) ?? "08:00");
  const [daily, setDaily] = useState(now.digest_at !== null);
  const [at, setAt] = useState(minutes(now.digest_at) ?? "08:00");
  const { busy, problem, run } = useAction();
  const wanted = {
    zone: zone ?? now.zone,
    quiet_from: quiet ? from : null,
    quiet_to: quiet ? to : null,
    digest_at: daily ? at : null,
  };
  const same =
    wanted.zone === now.zone &&
    wanted.quiet_from === minutes(now.quiet_from) &&
    wanted.quiet_to === minutes(now.quiet_to) &&
    wanted.digest_at === minutes(now.digest_at);
  // The server can know a zone by a name that this browser does not list
  const zones = ZONES.includes(now.zone) ? ZONES : [now.zone, ...ZONES];
  return (
    <Section
      title="When email and phone notifications come"
      about="Notifications in the app always appear at once. Your phone hears within seconds, if you signed in to the Stratum app there. Email waits five minutes. Both leave out what you have read by then."
    >
      <Check
        isSelected={daily}
        onChange={setDaily}
        help="Only for email. Your phone still hears of each thing as it happens"
      >
        One email a day, with everything in it
      </Check>
      {daily && <TimeInput label="Send it at" value={at} onChange={setAt} />}
      <Check isSelected={quiet} onChange={setQuiet}>
        Quiet hours. {daily ? "Your phone waits" : "Email and your phone wait"} until they are over
      </Check>
      {quiet && (
        <div className="pair">
          <TimeInput label="From" value={from} onChange={setFrom} />
          <TimeInput label="Until" value={to} onChange={setTo} />
        </div>
      )}
      <Find
        label="Time zone"
        value={zone}
        choices={zones.map((id) => ({ id, text: id.replaceAll("_", " ") }))}
        onChange={setZone}
        hint="Also for reminders of what is due, which come at 8 in the morning"
      />
      {quiet && from === to && (
        <p className="field-error">Quiet hours need a beginning and an end that differ.</p>
      )}
      <Problem>{problem}</Problem>
      <Button
        tip="Only the times wait for this. What you tick above is saved at once"
        isDisabled={busy || same || !zone || (quiet && from === to)}
        onPress={() => void run(() => savePreferences(org, now, wanted))}
      >
        Save times
      </Button>
    </Section>
  );
}
