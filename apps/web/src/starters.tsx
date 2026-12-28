/** Templates that come with Stratum: by field of work, by typing, and what is inside each. */
import { data, type Starter, type StarterTask } from "@stratum/api-client";
import { Button, Dialog, SearchInput, Tip } from "@stratum/ui";
import { queryOptions, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { api } from "./data.ts";
import { Problem } from "./parts.tsx";
import { byField, count, findStarters, sayOutline } from "./starter-words.ts";

/** Goes before the key of one, where templates of the organization have their id. */
export const STARTER = "starter:";

/** They change only when Stratum does. Without their tasks, because there are many. */
export const startersQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["starters", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/starters", { params: { path: { org_id } } })),
    staleTime: Number.POSITIVE_INFINITY,
  });

const starterQuery = (org_id: string, key: string) =>
  queryOptions({
    queryKey: ["starters", org_id, key],
    queryFn: () =>
      data(api.GET("/v1/orgs/{org_id}/starters/{key}", { params: { path: { org_id, key } } })),
    staleTime: Number.POSITIVE_INFINITY,
  });

interface Props {
  org: string;
  /** The field of work that is open. */
  field: string | undefined;
  creates: boolean;
}

export function Starters({ org, field, creates }: Props) {
  const { data: all, isError } = useQuery(startersQuery(org));
  const [typed, setTyped] = useState("");
  const [reading, setReading] = useState<Starter | null>(null);
  const fields = byField(all ?? []);
  const open = field ? fields.get(field) : undefined;
  const asked = typed.trim() !== "";
  // The link that was pressed is gone, so whoever goes by keyboard goes on from the new title
  const title = useRef<HTMLHeadingElement>(null);
  const before = useRef(field);
  useEffect(() => {
    if (before.current !== field) title.current?.focus();
    before.current = field;
  }, [field]);
  const shown = asked ? findStarters(all ?? [], typed) : open;
  return (
    <section className="starters" aria-labelledby="starters-title">
      <h2 id="starters-title" className="starters-title" ref={open ? null : title} tabIndex={-1}>
        From Stratum
      </h2>
      {isError && <Problem>These templates did not load. Open the page again.</Problem>}
      {!all && !isError && <p role="status">Loading templates from Stratum</p>}
      {all && (
        <>
          <p className="more">
            {all.length} templates from {fields.size} fields of work. A project made from one is
            yours to change.
          </p>
          <SearchInput label="Find a template" value={typed} onChange={setTyped} maxLength={100} />
          <p role="status" className={asked ? "quiet" : "visually-hidden"}>
            {asked &&
              (shown?.length
                ? `${count(shown.length, "template")} found`
                : "No template like that. Try the kind of work, such as event or building.")}
          </p>
          {!asked && open && (
            <div className="starters-open">
              <h3 ref={title} tabIndex={-1}>
                {field}
              </h3>
              <Link to="/o/$org/templates" params={{ org }}>
                All fields of work
              </Link>
            </div>
          )}
          {shown ? (
            shown.length > 0 && (
              <div className="lines-pane">
                <ul className="lines" aria-label="From Stratum">
                  {shown.map((s) => (
                    <li key={s.key}>
                      <div>
                        <p className="line-title">{s.name}</p>
                        <p>{s.description}</p>
                        <p className="quiet">
                          {asked && `${s.category}. `}
                          {sayOutline(s.outline)}
                        </p>
                      </div>
                      <div className="row">
                        {creates && <Begin org={org} starter={s} />}
                        <Button
                          kind="quiet"
                          aria-label={`Look inside ${s.name}`}
                          onPress={() => setReading(s)}
                        >
                          Look inside
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )
          ) : (
            <ul className="starter-fields" aria-label="Fields of work">
              {[...fields].map(([name, plans]) => (
                <li key={name}>
                  <Link to="/o/$org/templates" params={{ org }} search={{ field: name }}>
                    {name}
                  </Link>
                  <span className="count">{count(plans.length, "template")}</span>
                  <p className="quiet">
                    {plans
                      .slice(0, 3)
                      .map((s) => s.name)
                      .join(", ")}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <Inside org={org} starter={reading} creates={creates} onClose={() => setReading(null)} />
    </section>
  );
}

interface BeginProps {
  org: string;
  starter: Starter;
  tip?: string;
}

function Begin({ org, starter, tip }: BeginProps) {
  const link = (
    <Link
      to="/o/$org/new-project"
      params={{ org }}
      search={{ template: STARTER + starter.key }}
      aria-label={`Start a project from ${starter.name}`}
    >
      Start a project
    </Link>
  );
  return tip ? <Tip text={tip}>{link}</Tip> : link;
}

interface InsideProps {
  org: string;
  starter: Starter | null;
  /** Whether to offer a project from it. */
  creates: boolean;
  onClose: () => void;
}

/** Every task of a template, before anyone decides for it. */
export function Inside({ org, starter, creates, onClose }: InsideProps) {
  return (
    <Dialog title={starter?.name ?? ""} isOpen={starter !== null} onClose={onClose}>
      {starter && (
        <>
          <p>{starter.description}</p>
          <p className="quiet">
            {sayOutline(starter.outline)}: {starter.outline.roles.map((r) => r.name).join(", ")}
          </p>
          <Tasks org={org} plan={starter.key} />
          <div className="row">
            {creates && (
              <Begin
                org={org}
                starter={starter}
                tip="Opens the form with this template chosen. Nothing is made yet"
              />
            )}
            <Button kind="quiet" onPress={onClose}>
              Close
            </Button>
          </div>
        </>
      )}
    </Dialog>
  );
}

function Tasks({ org, plan }: { org: string; plan: string }) {
  const { data: found, isError } = useQuery(starterQuery(org, plan));
  if (isError) return <Problem>The tasks did not load. Close this and try again.</Problem>;
  if (!found) return <p role="status">Loading the tasks</p>;
  // Each phase with what is in it
  const phases: { title: string; tasks: StarterTask[] }[] = [];
  for (const t of found.tasks) {
    if (t.level === 1) phases.push({ title: t.title, tasks: [] });
    else phases.at(-1)?.tasks.push(t);
  }
  return phases.map((phase) => (
    <section key={phase.title} className="starter-phase" aria-label={phase.title}>
      <h3>{phase.title}</h3>
      <ul>
        {phase.tasks.map((t) => (
          // Titles differ within a template
          <li key={t.title} data-level={t.level}>
            <span>{t.title}</span>
            {t.role && (
              <span className="quiet">
                {t.role}, {t.days ? count(t.days, "day") : "milestone"}
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  ));
}
