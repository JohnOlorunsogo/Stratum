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
import { Linking, Pressable, View } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";
import { useAction } from "./action.ts";
import { api, queries } from "./api.ts";
import { Face } from "./art.tsx";
import { Compose } from "./compose.tsx";
import { onDay, when } from "./days.ts";
import { EDGE, LAYERS, RADIUS, SPACE, useColors } from "./look.ts";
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

function DoneMark() {
  const colors = useColors();
  return (
    <Svg width={22} height={22} viewBox="0 0 14 14" fill="none" aria-hidden accessible={false}>
      <Circle cx={7} cy={7} r={6} fill={colors.done} />
      <Path
        d="M4.3 7.2 6.2 9l3.5-3.8"
        stroke={colors.paneSolid}
        strokeWidth={1.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </Svg>
  );
}

export function PortalHome({ org }: { org: string }) {
  const router = useRouter();
  const found = useQuery(portalsQuery(org));
  return (
    <Screen onRefresh={() => found.refetch()}>
      {!found.data && (
        <Waiting what="your projects" error={found.error} onAgain={() => void found.refetch()} />
      )}
      {found.data?.length === 0 && (
        <Empty scene="portal-none" title="No project is shared with you now">
          If you expected one, ask the people you work with to invite you again.
        </Empty>
      )}
      {found.data && found.data.length > 0 && (
        <Sheet>
          {found.data.map((p, i) => (
            <Line
              key={p.id}
              first={i === 0}
              opens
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
              {p.waiting > 0 && <Words tone="accent">{p.waiting} waiting for you</Words>}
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
  const colors = useColors();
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
  const pct = Math.min(100, Math.round((100 * view.shared_done) / Math.max(1, view.shared)));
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
      <Sheet padded amber={!nothing}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.small }}>
          {nothing && <DoneMark />}
          <Heading>{nothing ? "Nothing is waiting for you" : "Waiting for you"}</Heading>
        </View>
        {!nothing && (
          <View style={{ gap: SPACE.small }}>
            {asked.map((a) => (
              <Pressable
                key={a.id}
                accessibilityRole="button"
                onPress={() => open(a.about, a.about_id)}
                style={({ pressed }) => ({
                  padding: SPACE.base,
                  borderRadius: RADIUS.card,
                  backgroundColor: colors.raised,
                  boxShadow: EDGE.raised(colors),
                  gap: SPACE.hair,
                  opacity: pressed ? 0.85 : 1,
                })}
              >
                <Words strong>Approve {a.rounds[0]?.title}</Words>
                <Note>
                  Asked by {a.rounds[0]?.asked_by || "the team"}
                  {a.rounds[0]?.wanted_by && `, answer wanted by ${onDay(a.rounds[0].wanted_by)}`}
                </Note>
              </Pressable>
            ))}
            {turns.map((t) => (
              <Pressable
                key={t.id}
                accessibilityRole="button"
                onPress={() => open("task", t.id)}
                style={({ pressed }) => ({
                  padding: SPACE.base,
                  borderRadius: RADIUS.card,
                  backgroundColor: colors.raised,
                  boxShadow: EDGE.raised(colors),
                  gap: SPACE.hair,
                  opacity: pressed ? 0.85 : 1,
                })}
              >
                <Words strong>{t.title}</Words>
                <Note>
                  {t.note ?? "The team needs something from you"}
                  {t.due_on && `, due ${onDay(t.due_on)}`}
                </Note>
              </Pressable>
            ))}
          </View>
        )}
      </Sheet>
      <Section title="Plan">
        {view.items.length === 0 ? (
          <Sheet padded>
            <Note>The team has not shared any steps yet.</Note>
          </Sheet>
        ) : (
          <Sheet>
            <View style={{ padding: SPACE.wide, gap: SPACE.small }}>
              <Note>
                {view.shared_done} of {view.shared} done
              </Note>
              <View
                aria-hidden
                accessible={false}
                style={{
                  height: 10,
                  borderRadius: 5,
                  backgroundColor: colors.well,
                  borderWidth: 1,
                  borderColor: colors.lineControl,
                  overflow: "hidden",
                }}
              >
                <View
                  style={{
                    width: `${pct}%`,
                    height: "100%",
                    borderRadius: 5,
                    backgroundColor: LAYERS.plan,
                  }}
                />
              </View>
            </View>
            {view.items.map((t) => (
              <Line key={t.id} opens onPress={() => open("task", t.id)}>
                <Words strong>{t.title}</Words>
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
        )}
      </Section>
      <Section title="Files">
        {view.files.length === 0 ? (
          <Sheet padded>
            <Note>No files yet.</Note>
          </Sheet>
        ) : (
          <Sheet>
            {view.files.map((f, i) => (
              <Line
                key={f.id}
                first={i === 0}
                glyph="files"
                opens
                onPress={() => open("file", f.id)}
              >
                <Words strong>{f.name}</Words>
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
              <Line key={a.id} first={i === 0} opens onPress={() => open(a.about, a.about_id)}>
                <Words strong>{a.rounds[0]?.title}</Words>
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
    return (
      <Empty scene="gone" title="This is not shared with you any more">
        The team took it back.
      </Empty>
    );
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
  const colors = useColors();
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
      <View
        style={{
          gap: SPACE.base,
          padding: SPACE.wide,
          borderRadius: RADIUS.card,
          backgroundColor: colors.raised,
          boxShadow: EDGE.raised(colors),
        }}
      >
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
        {now.note && <Words tone="ink2">{now.note}</Words>}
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
              {why && <Words tone="ink2">{why}</Words>}
            </View>
          );
        })}
      </View>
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
  const pictures = new Map(
    list.data?.pages.flatMap((p) => p.pictures.map((one) => [one.user_id, one.picture])),
  );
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
          pictures={pictures}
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
  /** Of those who wrote something, by their id. */
  pictures: Map<string, string>;
  onReply: (body: RichTextDoc, key: string) => Promise<unknown>;
}

function PortalOne({ thread, at, writes, pictures, onReply }: PortalOneProps) {
  const [replying, setReplying] = useState(false);
  return (
    <View style={{ gap: SPACE.small }}>
      <Message message={thread} here={thread.id === at} picture={pictures.get(thread.author_id)} />
      {thread.replies.map((r) => (
        <View key={r.id} style={{ marginLeft: 20 }}>
          <Message message={r} here={r.id === at} picture={pictures.get(r.author_id)} />
        </View>
      ))}
      {writes && thread.body && (
        <View style={{ marginLeft: 20 }}>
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
        </View>
      )}
    </View>
  );
}

interface MessageProps {
  message: PortalComment;
  here: boolean;
  picture: string | undefined;
}

function Message({ message: m, here, picture }: MessageProps) {
  const colors = useColors();
  if (!m.body)
    return (
      <View
        style={{
          padding: SPACE.base,
          borderRadius: RADIUS.card,
          backgroundColor: colors.raised,
          boxShadow: EDGE.raised(colors),
        }}
      >
        <Note>This message was deleted.</Note>
      </View>
    );
  const named: Named[] = m.named.map((n) => ({ kind: "user", ...n }));
  return (
    <View
      style={{
        gap: SPACE.small,
        padding: SPACE.base,
        borderRadius: RADIUS.card,
        backgroundColor: colors.raised,
        boxShadow: here
          ? `0 0 0 2px ${colors.accent}, ${EDGE.raised(colors)}`
          : EDGE.raised(colors),
      }}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.small }}>
        <Face name={m.author || "Someone"} size={30} picture={picture} />
        <Note style={{ flex: 1 }}>
          <Note strong tone={here ? "accent" : "ink"}>
            {m.author}
          </Note>
          , {when(m.created_at)}
          {m.edited_at && ", edited"}
        </Note>
      </View>
      <RichText doc={m.body} named={named} />
    </View>
  );
}
