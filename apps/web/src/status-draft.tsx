/** A draft of the next status, by AI. It is only ever text for the form: a person changes it and
 * posts it, or does without. */
import { data, newKey, type Proposal, type ProposalSource, type Run } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Button, Dialog, Notice, Pick } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useAction } from "./action.ts";
import {
  factsQuery,
  proposalQuery,
  reloadAsked,
  runQuery,
  unlessOff,
  unsettledQuery,
  useLiveAsked,
} from "./ai-data.ts";
import { leavesFacts, sayWhy } from "./ai-words.ts";
import { api, queries } from "./data.ts";
import { Problem, when } from "./parts.tsx";

const FEATURE = "status_draft";

interface Props {
  org: string;
  project: string;
  /** Puts it in the form. */
  onUse: (text: string, run: string) => void;
  /** It is in the form, and the draft is gone from above it. */
  onUsed: () => void;
  /** Whether one is on its way or open here. */
  onHas: (has: boolean) => void;
}

export function StatusDraft({ org, project, onUse, onUsed, onHas }: Props) {
  useLiveAsked(org);
  const here = useRef<HTMLDivElement>(null);
  // What was asked on this screen. Before that, what is left from another
  const [mine, setMine] = useState<string | null>(null);
  const { data: left, isPending: looking } = useQuery(unsettledQuery(org, project));
  const id = mine ?? left?.find((r) => r.feature === FEATURE)?.id;
  const { data: run, isLoading: finding } = useQuery({
    ...runQuery(org, id ?? ""),
    enabled: id !== undefined,
  });
  const made = run?.proposal_id ?? undefined;
  const {
    data: draft,
    error,
    isLoading: opening,
  } = useQuery({
    ...proposalQuery(org, made ?? ""),
    enabled: made !== undefined,
  });
  const { busy, problem, run: act } = useAction();
  const attempt = useRef("");
  const used = useRef(false);
  const path = { org_id: org };

  const ask = () =>
    void act(async () => {
      attempt.current ||= newKey();
      const now = await unlessOff(() =>
        data(
          api.POST("/v1/orgs/{org_id}/ai/runs", {
            params: { path, header: { "idempotency-key": attempt.current } },
            body: { feature: FEATURE, project_id: project, today: today() },
          }),
        ),
      );
      attempt.current = "";
      queries.setQueryData(runQuery(org, now.id).queryKey, now);
      setMine(now.id);
      // The button is gone now
      here.current?.focus();
    });
  const stop = (it: Run) =>
    void act(async () => {
      const now = await data(
        api.POST("/v1/orgs/{org_id}/ai/runs/{run_id}/stop", {
          params: { path: { ...path, run_id: it.id } },
        }),
      );
      queries.setQueryData(runQuery(org, it.id).queryKey, now);
      here.current?.focus();
    });
  const settled = async () => {
    queries.setQueryData(unsettledQuery(org, project).queryKey, []);
    setMine(null);
    await reloadAsked(org);
  };
  const use = (it: Proposal) =>
    act(async () => {
      const taken = await unlessOff(() =>
        data(
          api.POST("/v1/orgs/{org_id}/ai/proposals/{proposal_id}/take", {
            params: { path: { ...path, proposal_id: it.id } },
          }),
        ),
      );
      onUse(taken.sentences.map((s) => s.text).join(" "), taken.run_id);
      used.current = true;
      await settled();
    });

  const working = run !== undefined && run.ended_at === null;
  const open = draft?.state === "open" ? draft : undefined;
  const failed = run?.state === "failed" ? run : undefined;
  const has = working || open !== undefined;
  useEffect(() => onHas(has), [onHas, has]);
  useEffect(() => {
    // Not before the draft is gone, or the page would move away from under the form
    if (has || !used.current) return;
    used.current = false;
    onUsed();
  });
  return (
    <div className="draft" ref={here} tabIndex={-1}>
      <p role="status" className={working ? undefined : "visually-hidden"}>
        {working && "Reading what changed, and writing a draft. This can take two minutes."}
        {open && "The draft is ready."}
        {run?.state === "stopped" && "Stopped."}
      </p>
      {failed && <Failed org={org} project={project} run={failed} />}
      <Problem>{problem ?? error?.message ?? null}</Problem>
      {working && (
        <Button isDisabled={busy} onPress={() => stop(run)}>
          Stop
        </Button>
      )}
      {open && (
        <Drafted
          org={org}
          project={project}
          draft={open}
          busy={busy}
          onUse={() => void use(open)}
          onDropped={async () => {
            await settled();
            here.current?.focus();
          }}
        />
      )}
      {!working && !open && (
        <Button
          isDisabled={busy || looking || finding || opening}
          tip="Sends what changed since the last status to your organization’s model. Nothing is posted"
          onPress={ask}
        >
          {failed ? "Try again" : "Draft with AI"}
        </Button>
      )}
    </div>
  );
}

function Failed({ org, project, run }: { org: string; project: string; run: Run }) {
  const { data: facts = [] } = useQuery({
    ...factsQuery(org, run.id),
    enabled: leavesFacts(run.why),
  });
  return (
    <>
      <Notice tone="problem">
        <p>{sayWhy(run.why)}</p>
      </Notice>
      {facts.length > 0 && (
        <section className="draft-paper" aria-label="What it found">
          <h3>What it found, to write it yourself</h3>
          <ul className="draft-sources">
            {facts.map((f) => (
              <li key={f.id}>
                <Rests org={org} project={project} on={f} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

interface DraftedProps {
  org: string;
  project: string;
  draft: Proposal;
  busy: boolean;
  onUse: () => void;
  onDropped: () => Promise<void>;
}

function Drafted({ org, project, draft, busy, onUse, onDropped }: DraftedProps) {
  const [dropping, setDropping] = useState(false);
  const of = new Map(draft.sources.map((s) => [s.id, s]));
  const nothing = draft.sentences.length === 0;
  const { busy: closing, problem, run } = useAction();
  const close = () =>
    void run(async () => {
      await refuse(org, draft.id, null);
      await onDropped();
    });
  return (
    <section className="draft-paper" aria-label="Drafted by AI">
      <h3>Drafted by AI</h3>
      <p className="quiet">Made {when(draft.made_at)}, from the project as it was then.</p>
      {nothing && draft.left_out === 0 && (
        <p>There was nothing new to report. To look again, close this and ask once more.</p>
      )}
      {!nothing && (
        <ol className="draft-lines">
          {draft.sentences.map((s, n) => (
            // Two may say the same, and none ever moves
            // biome-ignore lint/suspicious/noArrayIndexKey: see above
            <li key={n}>
              <p className="said">{s.text}</p>
              <ul className="draft-sources" aria-label="It rests on">
                {s.sources.map((id) => {
                  const on = of.get(id);
                  return (
                    on && (
                      <li key={id}>
                        <Rests org={org} project={project} on={on} />
                      </li>
                    )
                  );
                })}
              </ul>
            </li>
          ))}
        </ol>
      )}
      {draft.left_out > 0 && (
        <p className="quiet">
          {draft.left_out === 1 ? "One sentence is" : `${draft.left_out} sentences are`} left out,
          because what they rest on is gone or no longer open to you.
        </p>
      )}
      {draft.sources.some((s) => s.kind === "budget") && (
        <Notice>
          <p>
            It speaks of the budget, which only leads and managers see. Everyone who can open the
            project reads a status.
          </p>
        </Notice>
      )}
      <div className="row">
        {!nothing && (
          <Button isDisabled={busy} tip="Puts it below, where you can change it" onPress={onUse}>
            Use this text
          </Button>
        )}
        {nothing ? (
          <Button isDisabled={closing} onPress={close}>
            Close
          </Button>
        ) : (
          <Button kind="quiet" isDisabled={busy} onPress={() => setDropping(true)}>
            No thanks
          </Button>
        )}
      </div>
      <Problem>{problem}</Problem>
      <Drop
        org={org}
        draft={draft}
        isOpen={dropping}
        onClose={() => setDropping(false)}
        onDropped={onDropped}
      />
    </section>
  );
}

const refuse = (org_id: string, proposal_id: string, reason: Exclude<Reason, "none"> | null) =>
  unlessOff(() =>
    api.POST("/v1/orgs/{org_id}/ai/proposals/{proposal_id}/refuse", {
      params: { path: { org_id, proposal_id } },
      body: { reason },
    }),
  );

type Reason = "none" | "wrong" | "incomplete" | "wording" | "not_needed";
const REASONS: { id: Reason; text: string }[] = [
  { id: "none", text: "Rather not say" },
  { id: "wrong", text: "Something in it is wrong" },
  { id: "incomplete", text: "What matters is missing" },
  { id: "wording", text: "I would say it differently" },
  { id: "not_needed", text: "I do not need it" },
];

interface DropProps {
  org: string;
  draft: Proposal;
  isOpen: boolean;
  onClose: () => void;
  onDropped: () => Promise<void>;
}

function Drop({ org, draft, isOpen, onClose, onDropped }: DropProps) {
  const [reason, setReason] = useState<Reason>("none");
  const { busy, problem, run } = useAction();
  const drop = () =>
    void run(async () => {
      await refuse(org, draft.id, reason === "none" ? null : reason);
      onClose();
      await onDropped();
    });
  return (
    <Dialog title="Drop this draft?" isOpen={isOpen} onClose={onClose}>
      <p>It is gone then. You can ask for another at any time.</p>
      <Pick
        label="Why"
        help="Only this reason is kept, never what the draft said"
        value={reason}
        choices={REASONS}
        onChange={setReason}
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button kind="primary" isDisabled={busy} onPress={drop}>
          Drop it
        </Button>
        <Button kind="quiet" onPress={onClose}>
          Keep it
        </Button>
      </div>
    </Dialog>
  );
}

/** What a sentence rests on, as a way to look for oneself. */
function Rests({ org, project, on }: { org: string; project: string; on: ProposalSource }) {
  const params = { org, project };
  if (on.kind === "task")
    return (
      <Link to="/o/$org/p/$project" params={params} search={{ task: on.record_id }}>
        {on.text}
      </Link>
    );
  if (on.kind === "file")
    return (
      <Link to="/o/$org/p/$project/files" params={params} search={{ file: on.record_id }}>
        {on.text}
      </Link>
    );
  if (on.kind === "budget")
    return (
      <Link to="/o/$org/p/$project/budget" params={params}>
        {on.text}
      </Link>
    );
  return <span>{on.text}</span>;
}
