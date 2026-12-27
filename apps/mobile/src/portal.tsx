/** What a client sees: whose turn it is, the plan, the files and the conversation. */
import {
  data,
  type PortalApproval,
  type PortalComment,
  type PortalThread,
  type PortalView,
  type SharedFile,
} from "@stratum/api-client";
import { clientRound } from "@stratum/shared/client-words";
import type { Named, RichTextDoc } from "@stratum/shared/rich";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { useState } from "react";
import { Linking, View } from "react-native";
import { useAction } from "./action.ts";
import { api, queries } from "./api.ts";
import { Compose } from "./compose.tsx";
import { onDay, when } from "./days.ts";
import { SPACE } from "./look.ts";
import { type Category, Stamp, StatusMark } from "./marks.tsx";
import { portalsQuery, portalTalkQuery, useSeen } from "./queries.ts";
import { RichText } from "./rich.tsx";
import {
  Button,
  Empty,
  Field,
  Heading,
  Line,
  Loading,
  Note,
  Notice,
  Problem,
  Row,
  Screen,
  Section,
  Sheet,
  Waiting,
  Words,
} from "./ui.tsx";

const STAGES: Record<"planned" | "going_on" | "done", [Category, string]> = {
  planned: ["ready", "Planned"],
  going_on: ["active", "Under way"],
  done: ["done", "Done"],
};

export function PortalHome({ org }: { org: string }) {
  const router = useRouter();
  const found = useQuery(portalsQuery(org));
  return (
    <Screen onRefresh={() => found.refetch()}>
      {!found.data && (
        <Waiting what="your projects" error={found.error} onAgain={() => void found.refetch()} />
      )}
      {found.data?.length === 0 && (
        <Empty title="No project is shared with you now">
          If you expected one, ask the people you work with to invite you again.
        </Empty>
      )}
      {found.data && found.data.length > 0 && (
        <Sheet>
          {found.data.map((p, i) => (
            <Line
              key={p.id}
              first={i === 0}
              onPress={() => router.push(`/o/${org}/portal/${p.id}` as "/")}
            >
              <Words strong>{p.name}</Words>
              <Note>
                {[
                  p.archived && "Closed",
                  p.due_on && `Due ${onDay(p.due_on)}`,
                  p.lead && `Led by ${p.lead}`,
                ]
                  .filter(Boolean)
                  .join(". ")}
              </Note>
              {p.waiting > 0 && <Words tone="blueprint">{p.waiting} waiting for you</Words>}
            </Line>
          ))}
        </Sheet>
      )}
    </Screen>
  );
}

interface ViewProps {
  org: string;
  view: PortalView;
}

export function Whole({ org, view, comment }: ViewProps & { comment: string | undefined }) {
  useSeen(org, view.id);
  const router = useRouter();
  const open = (about: string, id: string) =>
    router.push(`/o/${org}/portal/${view.id}?${about}=${id}` as "/");
  const asked = view.approvals.filter((a) => a.state === "asked");
  const decided = view.approvals.filter((a) => a.state !== "asked");
  // What needs an approval is listed once, as that
  const turns = view.items.filter(
    (t) => t.waits_for_client && !asked.some((a) => a.about_id === t.id),
  );
  const nothing = asked.length + turns.length === 0;
  return (
    <>
      <View style={{ gap: SPACE.hair }}>
        <Heading size="title">{view.name}</Heading>
        <Note>
          {view.organization}
          {view.client && ` for ${view.client}`}
        </Note>
      </View>
      {view.archived && (
        <Notice>
          <Words>This project is closed. You can still read everything here.</Words>
        </Notice>
      )}
      <Section title={nothing ? "Nothing is waiting for you" : "Waiting for you"}>
        {!nothing && (
          <Sheet>
            {asked.map((a, i) => (
              <Line key={a.id} first={i === 0} onPress={() => open(a.about, a.about_id)}>
                <Words strong>Approve {a.rounds[0]?.title}</Words>
                <Note>
                  Asked by {a.rounds[0]?.asked_by || "the team"}
                  {a.rounds[0]?.wanted_by && `, answer wanted by ${onDay(a.rounds[0].wanted_by)}`}
                </Note>
              </Line>
            ))}
            {turns.map((t, i) => (
              <Line key={t.id} first={asked.length + i === 0} onPress={() => open("task", t.id)}>
                <Words strong>{t.title}</Words>
                <Note>
                  {t.note ?? "The team needs something from you"}
                  {t.due_on && `, due ${onDay(t.due_on)}`}
                </Note>
              </Line>
            ))}
          </Sheet>
        )}
      </Section>
      <Section title="Plan">
        {view.items.length === 0 ? (
          <Note>The team has not shared any steps yet.</Note>
        ) : (
          <>
            <Note>
              {view.shared_done} of {view.shared} done
            </Note>
            <Sheet>
              {view.items.map((t, i) => (
                <Line key={t.id} first={i === 0} onPress={() => open("task", t.id)}>
                  <Words>{t.title}</Words>
                  <Row>
                    <StatusMark category={STAGES[t.stage][0]} name={STAGES[t.stage][1]} />
                    <Note>
                      {t.milestone && "Milestone. "}
                      {t.due_on ? onDay(t.due_on) : "No date yet"}
                    </Note>
                  </Row>
                </Line>
              ))}
            </Sheet>
          </>
        )}
      </Section>
      <Section title="Files">
        {view.files.length === 0 ? (
          <Note>No files yet.</Note>
        ) : (
          <Sheet>
            {view.files.map((f, i) => (
              <Line key={f.id} first={i === 0} onPress={() => open("file", f.id)}>
                <Words>{f.name}</Words>
                <Note>Version {f.number}</Note>
              </Line>
            ))}
          </Sheet>
        )}
      </Section>
      {decided.length > 0 && (
        <Section title="Decisions">
          <Sheet>
            {decided.map((a, i) => (
              <Line key={a.id} first={i === 0} onPress={() => open(a.about, a.about_id)}>
                <Words>{a.rounds[0]?.title}</Words>
                <Stamp standing={a.state} reader="client" />
              </Line>
            ))}
          </Sheet>
        </Section>
      )}
      <Section title="Messages">
        <PortalTalk org={org} view={view} about={{}} at={comment} />
      </Section>
    </>
  );
}

interface ThingProps extends ViewProps {
  task: string | undefined;
  file: string | undefined;
  comment: string | undefined;
}

export function Thing({ org, view, task, file, comment }: ThingProps) {
  const id = (task ?? file) as string;
  useSeen(org, id);
  const step = view.items.find((t) => t.id === task);
  const shared = view.files.find((f) => f.id === file);
  const approval = view.approvals.find((a) => a.about_id === id);
  const name = step?.title ?? shared?.name ?? approval?.rounds[0]?.title;
  if (!name)
    return <Empty title="This is not shared with you any more">The team took it back.</Empty>;
  return (
    <>
      <View style={{ gap: SPACE.hair }}>
        <Heading size="title">{name}</Heading>
        <Note>
          {view.name}
          {step?.due_on && `, due ${onDay(step.due_on)}`}
        </Note>
        {step && <StatusMark category={STAGES[step.stage][0]} name={STAGES[step.stage][1]} />}
      </View>
      {step?.note && <Words>{step.note}</Words>}
      {approval && <Decide org={org} view={view} approval={approval} file={shared} />}
      {shared && !approval && (
        <OpenFile org={org} view={view} file={shared} number={shared.number} />
      )}
      {(step || shared) && (
        <Section title="Messages">
          <PortalTalk
            org={org}
            view={view}
            about={step ? { task_id: id } : { file_id: id }}
            at={comment}
          />
        </Section>
      )}
    </>
  );
}

function OpenFile({ org, view, file, number }: ViewProps & { file: SharedFile; number: number }) {
  const { busy, problem, run } = useAction();
  const open = async () => {
    const { url } = await data(
      api.GET(
        "/v1/orgs/{org_id}/portal/projects/{project_id}/files/{file_id}/versions/{number}/link",
        {
          params: { path: { org_id: org, project_id: view.id, file_id: file.id, number } },
        },
      ),
    );
    await Linking.openURL(url);
  };
  return (
    <>
      <Problem>{problem}</Problem>
      <Button disabled={busy} onPress={() => void run(open)}>{`Open version ${number}`}</Button>
    </>
  );
}

interface DecideProps extends ViewProps {
  approval: PortalApproval;
  file: SharedFile | undefined;
}

/** What is asked, and the answer. What was agreed stays as it was agreed. */
function Decide({ org, view, approval, file }: DecideProps) {
  const [returning, setReturning] = useState(false);
  const [sure, setSure] = useState(false);
  const [reason, setReason] = useState("");
  const { busy, problem, run } = useAction();
  const [now, ...before] = approval.rounds;
  if (!now) return null;
  const asked = approval.state === "asked";
  const answer = (decision: "approved" | "changes_requested") =>
    void run(async () => {
      try {
        await api.POST("/v1/orgs/{org_id}/portal/approvals/{approval_id}/decide", {
          params: { path: { org_id: org, approval_id: approval.id } },
          // The round they read: if the team asked again meanwhile, this is refused
          body: { round: now.number, decision, reason: reason.trim() || null },
        });
      } finally {
        await queries.invalidateQueries({ queryKey: ["portal", org] });
      }
      setReturning(false);
      setSure(false);
    });
  return (
    <Section title={asked ? "Your approval" : "Decision"}>
      {/* Once decided, the record below carries the stamp */}
      {asked && <Stamp standing={approval.state} reader="client" />}
      {asked && (
        <Words>
          {now.asked_by || "The team"} asks you to approve {now.title}
          {now.file_version !== null && `, version ${now.file_version}`}
          {now.due_on && `, due ${onDay(now.due_on)}`}
          {now.wanted_by && `. Answer wanted by ${onDay(now.wanted_by)}`}.
        </Words>
      )}
      {now.note && <Words tone="graphite2">{now.note}</Words>}
      {file && now.can_open && now.file_version !== null && (
        <OpenFile org={org} view={view} file={file} number={now.file_version} />
      )}
      <Problem>{problem}</Problem>
      {asked && view.acting && !view.archived && (
        <>
          {returning && (
            <Field
              label="What should change"
              value={reason}
              onChangeText={setReason}
              maxLength={2000}
              multiline
              autoFocus
            />
          )}
          {sure && <Words strong>Approve {now.title}? This cannot be taken back.</Words>}
          <Row>
            {!returning && (
              <Button
                kind="primary"
                disabled={busy}
                onPress={() => (sure ? answer("approved") : setSure(true))}
              >
                {sure ? "Yes, approve" : "Approve"}
              </Button>
            )}
            {!sure && (
              <Button
                kind={returning ? "primary" : "plain"}
                disabled={busy || (returning && !reason.trim())}
                onPress={() => (returning ? answer("changes_requested") : setReturning(true))}
              >
                {returning ? "Send" : "Ask for changes"}
              </Button>
            )}
            {(returning || sure) && (
              <Button
                kind="quiet"
                onPress={() => {
                  setReturning(false);
                  setSure(false);
                }}
              >
                Cancel
              </Button>
            )}
          </Row>
        </>
      )}
      {(asked ? before : approval.rounds).map((r) => {
        const { standing, decider, decided_at, reason: why, title } = clientRound(r);
        return (
          <View key={r.number} style={{ gap: SPACE.hair }}>
            <Stamp standing={standing} reader="client" />
            <Note>
              {title}
              {decided_at && `, ${decider ?? "someone"}, ${when(decided_at)}`}
            </Note>
            {why && <Words tone="graphite2">{why}</Words>}
          </View>
        );
      })}
    </Section>
  );
}

// --- the conversation ----------------------------------------------------------------

interface PortalTalkProps extends ViewProps {
  about: { task_id?: string; file_id?: string };
  at: string | undefined;
}

function PortalTalk({ org, view, about, at }: PortalTalkProps) {
  const list = useInfiniteQuery(portalTalkQuery(org, view.id, about));
  const writes = view.acting && !view.archived;
  const threads = list.data?.pages.flatMap((p) => p.items) ?? [];
  const send =
    (to: { task_id?: string; file_id?: string; reply_to?: string }) =>
    async (body: RichTextDoc, key: string) => {
      await api.POST("/v1/orgs/{org_id}/portal/projects/{project_id}/comments", {
        params: { path: { org_id: org, project_id: view.id }, header: { "idempotency-key": key } },
        body: { ...to, body },
      });
      await queries.invalidateQueries({ queryKey: ["comments", org, view.id] });
    };
  if (!list.data)
    return list.error ? (
      <Problem>The messages did not load.</Problem>
    ) : (
      <Loading what="the messages" />
    );
  return (
    <>
      {writes && (
        <Compose
          draft={`portal ${about.task_id ?? about.file_id ?? view.id}`}
          label="New message"
          button="Send to the team"
          named={[]}
          onSend={send(about)}
        />
      )}
      {threads.length === 0 && <Note>No messages yet.</Note>}
      {threads.map((t) => (
        <PortalOne
          key={t.id}
          thread={t}
          at={at}
          writes={writes}
          onReply={send({ reply_to: t.id })}
        />
      ))}
      {list.hasNextPage && (
        <Button disabled={list.isFetching} onPress={() => void list.fetchNextPage()}>
          Show older messages
        </Button>
      )}
    </>
  );
}

interface PortalOneProps {
  thread: PortalThread;
  at: string | undefined;
  writes: boolean;
  onReply: (body: RichTextDoc, key: string) => Promise<unknown>;
}

function PortalOne({ thread, at, writes, onReply }: PortalOneProps) {
  const [replying, setReplying] = useState(false);
  return (
    <Sheet>
      {[thread, ...thread.replies].map((m, i) => (
        <Line key={m.id} first={i === 0}>
          <Message message={m} here={m.id === at} />
        </Line>
      ))}
      {writes && thread.body && (
        <Line>
          {replying ? (
            <Compose
              draft={thread.id}
              label="Reply"
              button="Reply to the team"
              named={[]}
              onSend={onReply}
              onClose={() => setReplying(false)}
            />
          ) : (
            <Row>
              <Button
                kind="quiet"
                label={`Reply to ${thread.author}`}
                onPress={() => setReplying(true)}
              >
                Reply
              </Button>
            </Row>
          )}
        </Line>
      )}
    </Sheet>
  );
}

function Message({ message: m, here }: { message: PortalComment; here: boolean }) {
  if (!m.body) return <Note>This message was deleted.</Note>;
  const named: Named[] = m.named.map((n) => ({ kind: "user", ...n }));
  return (
    <>
      <Note>
        <Note strong tone={here ? "blueprint" : "graphite"}>
          {m.author}
        </Note>
        , {when(m.created_at)}
        {m.edited_at && ", edited"}
      </Note>
      <RichText doc={m.body} named={named} />
    </>
  );
}
