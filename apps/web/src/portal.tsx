/** What a client sees: whose turn it is, the plan, the files and the conversation. The team opens
 * the same page to see what its client sees, with every button off. */
import type { PortalApproval, PortalProject, PortalView, SharedFile } from "@stratum/api-client";
import { clientRound } from "@stratum/shared/client-words";
import { Area, Button, Dialog, Notice, Progress, StatusMark } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { Link, Navigate } from "@tanstack/react-router";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useAction } from "./action.ts";
import {
  portalPicturesQuery,
  portalQuery,
  portalsQuery,
  reloadPortal,
  savePortalFile,
  useLivePortal,
} from "./client-data.ts";
import { api } from "./data.ts";
import { saySize } from "./file-words.ts";
import { useSeen } from "./notices.ts";
import { Page, Problem, Section, Sure } from "./parts.tsx";
import { PortalTalk } from "./portal-talk.tsx";
import { Loading } from "./project.tsx";
import { onDay, STATUSES } from "./projects.tsx";
import { Rounds, Stamp } from "./rounds.tsx";

const STAGES = {
  planned: <StatusMark category="ready" name="Planned" />,
  going_on: <StatusMark category="active" name="Under way" />,
  done: <StatusMark category="done" name="Done" />,
} as const;

// --- the projects of a client ---------------------------------------------------

export function PortalHome({ org }: { org: string }) {
  const { data: found, error } = useQuery(portalsQuery(org));
  if (error && !found) throw error;
  if (!found) return <Loading what="your projects" />;
  const [only] = found;
  if (only && found.length === 1)
    return <Navigate to="/o/$org/portal/$project" params={{ org, project: only.id }} replace />;
  return (
    <Page title="Your projects">
      {found.length === 0 ? (
        <div className="empty">
          <h2>No project is shared with you now</h2>
          <p>If you expected one, ask the people you work with to invite you again.</p>
        </div>
      ) : (
        <ul className="lines portal-list" aria-label="Your projects">
          {found.map((p) => (
            <li key={p.id}>
              <div>
                <p className="line-title">
                  <Link to="/o/$org/portal/$project" params={{ org, project: p.id }}>
                    {p.name}
                  </Link>
                </p>
                <p className="quiet">
                  <Standing project={p} />
                </p>
              </div>
              {p.waiting > 0 && <strong>{p.waiting} waiting for you</strong>}
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}

const Standing = ({ project: p }: { project: PortalProject }) => (
  <>
    {p.archived ? "Closed" : STATUSES[p.status as keyof typeof STATUSES]}
    {p.due_on && <>, due {onDay(p.due_on)}</>}
    {p.lead && <>, led by {p.lead}</>}
  </>
);

// --- one project ----------------------------------------------------------------

interface PortalProps {
  org: string;
  project: string;
  task?: string | undefined;
  file?: string | undefined;
  comment?: string | undefined;
}

export function Portal({ org, project, task, file, comment }: PortalProps) {
  useLivePortal(org);
  const { data: view, error } = useQuery(portalQuery(org, project));
  if (error && !view) throw error;
  if (!view) return <Loading />;
  const about = task ?? file;
  return (
    <section className="sheet" aria-labelledby="project-name">
      <title>{`${view.name} · Stratum`}</title>
      {!view.acting && (
        <Notice>
          <p>
            <strong>This is what the client sees.</strong> Only they can answer and write here.{" "}
            <Link to="/o/$org/p/$project/client" params={{ org, project }}>
              Back to the project
            </Link>
          </p>
        </Notice>
      )}
      <header className="sheet-head portal-head">
        <h1 id="project-name">{view.name}</h1>
        <p className="quiet">
          {view.organization}
          {view.client && ` for ${view.client}`}
        </p>
      </header>
      {view.archived && (
        <Notice>
          <p>This project is closed. You can still read everything here.</p>
        </Notice>
      )}
      {about ? (
        <Thing key={about} org={org} view={view} task={task} file={file} comment={comment} />
      ) : (
        <Whole org={org} view={view} comment={comment} />
      )}
    </section>
  );
}

interface ViewProps {
  org: string;
  view: PortalView;
}

const approvalOf = (view: PortalView, id: string) => view.approvals.find((a) => a.about_id === id);

function Whole({ org, view, comment }: ViewProps & { comment?: string | undefined }) {
  useSeen(org, view.id);
  const params = { org, project: view.id };
  const asked = view.approvals.filter((a) => a.state === "asked");
  const decided = view.approvals.filter((a) => a.state !== "asked");
  // What needs an approval is listed once, as that
  const turns = view.items.filter(
    (t) => t.waits_for_client && !asked.some((a) => a.about_id === t.id),
  );
  const nothing = asked.length + turns.length === 0;
  return (
    <>
      <section className="turns" aria-label="Waiting for you">
        <h2>{nothing ? "Nothing is waiting for you" : "Waiting for you"}</h2>
        {nothing && <p className="quiet">You get an email when something does.</p>}
        {!nothing && (
          <ul>
            {asked.map((a) => {
              const [round] = a.rounds;
              if (!round) return null;
              return (
                <li key={a.id}>
                  <div>
                    <p className="turn-title">
                      <Link to="/o/$org/portal/$project" params={params} search={searchOf(a)}>
                        Approve {round.title}
                      </Link>
                    </p>
                    <p className="quiet">
                      Asked by {round.asked_by || "the team"}
                      {round.wanted_by && <>, answer wanted by {onDay(round.wanted_by)}</>}
                    </p>
                  </div>
                </li>
              );
            })}
            {turns.map((t) => (
              <li key={t.id}>
                <div>
                  <p className="turn-title">
                    <Link to="/o/$org/portal/$project" params={params} search={{ task: t.id }}>
                      {t.title}
                    </Link>
                  </p>
                  <p className="quiet">
                    {t.note ?? "The team needs something from you"}
                    {t.due_on && <>, due {onDay(t.due_on)}</>}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
      <Section title="Plan" about={<Standing project={view} />}>
        {view.items.length === 0 ? (
          <p>The team has not shared any steps yet.</p>
        ) : (
          <>
            <div>
              <p>
                {view.shared_done} of {view.shared} done
              </p>
              <Progress
                label="Steps that are done"
                value={(100 * view.shared_done) / Math.max(1, view.shared)}
              />
            </div>
            <ul className="lines" aria-label="Plan">
              {view.items.map((t) => (
                <li key={t.id}>
                  <div>
                    <p className="line-title">
                      <Link to="/o/$org/portal/$project" params={params} search={{ task: t.id }}>
                        {t.title}
                      </Link>
                    </p>
                    <p className="quiet">
                      {t.milestone ? "Milestone" : null}
                      {t.milestone && t.due_on && ", "}
                      {t.start_on && !t.milestone && <>{onDay(t.start_on)} to </>}
                      {t.due_on ? onDay(t.due_on) : !t.milestone && "No date yet"}
                    </p>
                  </div>
                  {STAGES[t.stage]}
                </li>
              ))}
            </ul>
          </>
        )}
      </Section>
      <Section title="Files" about="What the team has shared with you.">
        {view.files.length === 0 && <p>No files yet.</p>}
        {view.files.length > 0 && (
          <ul className="lines" aria-label="Files">
            {view.files.map((f) => (
              <li key={f.id}>
                <div>
                  <p className="line-title">
                    <Link to="/o/$org/portal/$project" params={params} search={{ file: f.id }}>
                      {f.name}
                    </Link>
                  </p>
                  <p className="quiet">
                    Version {f.number}, {saySize(f.size)}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Section>
      {decided.length > 0 && (
        <Section title="Decisions" about="They stay as they were made.">
          <ul className="lines" aria-label="Decisions">
            {decided.map((a) => (
              <li key={a.id}>
                <Link to="/o/$org/portal/$project" params={params} search={searchOf(a)}>
                  {a.rounds[0]?.title}
                </Link>
                <Stamp standing={a.state} reader="client" />
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Messages" about="About the project as a whole. The team reads them all.">
        <PortalTalk org={org} view={view} place={{}} at={comment} />
      </Section>
    </>
  );
}

const searchOf = (a: PortalApproval) =>
  a.about === "task" ? { task: a.about_id } : { file: a.about_id };

// --- one step or file -----------------------------------------------------------

interface ThingProps extends ViewProps {
  task?: string | undefined;
  file?: string | undefined;
  comment?: string | undefined;
}

function Thing({ org, view, task, file, comment }: ThingProps) {
  const id = (task ?? file) as string;
  useSeen(org, id);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (!comment) heading.current?.focus();
  }, [comment]);
  const step = view.items.find((t) => t.id === task);
  const shared = view.files.find((f) => f.id === file);
  const approval = approvalOf(view, id);
  const back = (
    <p className="page-back">
      <Link to="/o/$org/portal/$project" params={{ org, project: view.id }}>
        All of {view.name}
      </Link>
    </p>
  );
  const name = step?.title ?? shared?.name ?? approval?.rounds[0]?.title;
  if (!name)
    return (
      <div className="empty">
        <h2>This is not shared with you any more</h2>
        {back}
      </div>
    );
  return (
    <article className="file" aria-labelledby="thing-name">
      {back}
      <header className="file-head">
        <div>
          <h2 id="thing-name" ref={heading} tabIndex={-1}>
            {name}
          </h2>
          {step && (
            <p className="quiet">
              {step.milestone && "Milestone"}
              {step.milestone && step.due_on && ", "}
              {step.due_on && <>due {onDay(step.due_on)}</>}
            </p>
          )}
        </div>
        {step && STAGES[step.stage]}
      </header>
      {step?.note && <p className="said">{step.note}</p>}
      {approval && <Decide org={org} view={view} approval={approval} />}
      {shared && <OneFile org={org} view={view} file={shared} approval={approval} />}
      {(step || shared) && (
        <Section title="Messages" about="The team reads them all.">
          <PortalTalk
            org={org}
            view={view}
            place={step ? { task_id: id } : { file_id: id }}
            at={comment}
          />
        </Section>
      )}
    </article>
  );
}

interface OneFileProps extends ViewProps {
  file: SharedFile;
  approval: PortalApproval | undefined;
}

function OneFile({ org, view, file, approval }: OneFileProps) {
  // The version that they are to decide on, even when a newer one was shared since
  const [round] = approval?.rounds ?? [];
  const wanted =
    approval?.state === "asked" && round?.can_open && round.file_version
      ? round.file_version
      : file.number;
  const pictures = useQuery(portalPicturesQuery(org, view.id, file.id, wanted));
  const { busy, problem, run } = useAction();
  const many = pictures.data?.length ?? 0;
  return (
    <>
      <div className="row">
        <Button
          isDisabled={busy}
          onPress={() => void run(() => savePortalFile(org, view.id, file.id, wanted))}
        >
          Download version {wanted}
        </Button>
      </div>
      <Problem>{problem}</Problem>
      {pictures.isError && !pictures.data && <p role="alert">The preview could not be loaded.</p>}
      {pictures.data && many === 0 && <p className="quiet">There is no preview. Download it.</p>}
      {many > 0 && (
        <section className="pages" aria-label="Preview" tabIndex={many > 1 ? 0 : -1}>
          {pictures.data?.map((p, i) => (
            <img
              // The same page under a fresh link stays the same picture
              key={`${wanted} ${i + 1}`}
              src={p.url}
              width={p.width}
              height={p.height}
              loading="lazy"
              alt={many > 1 ? `Page ${i + 1} of ${file.name}` : file.name}
            />
          ))}
          {many === 20 && (
            <p className="quiet">These are the first 20 pages. Download it for more.</p>
          )}
        </section>
      )}
    </>
  );
}

// --- deciding -------------------------------------------------------------------

interface DecideProps extends ViewProps {
  approval: PortalApproval;
}

function Decide({ org, view, approval }: DecideProps) {
  const [doing, setDoing] = useState<"approve" | "change" | null>(null);
  const [newest] = approval.rounds;
  // What they decide on is what they were shown when they began, also if the team asks about
  // something else meanwhile. The server then refuses, and says so in the dialog
  const [about, setAbout] = useState(newest);
  const begin = (what: "approve" | "change") => {
    setAbout(newest);
    setDoing(what);
  };
  if (!newest || !about) return null;
  const off = !view.acting || view.archived;
  // The question itself is above them
  const earlier = approval.state === "asked" ? approval.rounds.slice(1) : approval.rounds;
  const what = about.file_version ? (
    `version ${about.file_version} of ${about.title}`
  ) : (
    <>
      {about.title}
      {about.due_on && <>, due {onDay(about.due_on)},</>}
    </>
  );
  const send = async (decision: "approved" | "changes_requested", reason: string | null) => {
    try {
      await api.POST("/v1/orgs/{org_id}/portal/approvals/{approval_id}/decide", {
        params: { path: { org_id: org, approval_id: approval.id } },
        body: { round: about.number, decision, reason },
      });
    } finally {
      // Also when it was refused: a colleague may have been first
      await reloadPortal(org);
    }
  };
  return (
    <section
      className="decide"
      data-open={approval.state === "asked" || undefined}
      aria-label="Approval"
    >
      {approval.state === "asked" && (
        <div className="stack">
          <p>
            <strong>{newest.asked_by || "The team"} asks you to approve this.</strong>
            {newest.wanted_by && <> An answer is wanted by {onDay(newest.wanted_by)}.</>}
          </p>
          {newest.note && <p className="said">{newest.note}</p>}
          <div className="row">
            <Button kind="primary" isDisabled={off} onPress={() => begin("approve")}>
              Approve
            </Button>
            <Button isDisabled={off} onPress={() => begin("change")}>
              Ask for changes
            </Button>
          </div>
        </div>
      )}
      {earlier.length > 0 && (
        <Rounds about={newest.title} rounds={earlier.map(clientRound)} reader="client" />
      )}
      <Sure
        title={`Approve ${about.title}?`}
        button="Approve"
        isOpen={doing === "approve"}
        onClose={() => setDoing(null)}
        onSure={() => send("approved", null)}
      >
        <p>
          You approve {what} in your name, for everyone on your side. It is recorded with the time
          and can’t be taken back here.
        </p>
      </Sure>
      <Dialog title="Ask for changes" isOpen={doing === "change"} onClose={() => setDoing(null)}>
        <Changes
          onSend={(reason) => send("changes_requested", reason)}
          onDone={() => setDoing(null)}
        />
      </Dialog>
    </section>
  );
}

interface ChangesProps {
  onSend: (reason: string) => Promise<void>;
  onDone: () => void;
}

function Changes({ onSend, onDone }: ChangesProps) {
  const [reason, setReason] = useState("");
  const { busy, problem, run } = useAction();
  return (
    <form
      className="stack"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        void run(() => onSend(reason.trim())).then((ok) => ok && onDone());
      }}
    >
      <Area
        label="What should change?"
        hint="The team works from this, so say it in full"
        value={reason}
        onChange={setReason}
        maxLength={2000}
        rows={5}
        isRequired
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !reason.trim()}>
          Send to the team
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
