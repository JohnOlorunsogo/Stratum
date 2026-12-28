/** Comments in threads, each with a plain word on who reads them. */
import {
  type CommentView,
  data,
  ifMatch,
  type ProjectView,
  type Thread,
} from "@stratum/api-client";
import { type Named, type RichTextDoc, toWords } from "@stratum/shared/rich";
import { useInfiniteQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { Alert, View } from "react-native";
import { useAction } from "./action.ts";
import { api, queries } from "./api.ts";
import { Compose } from "./compose.tsx";
import { when } from "./days.ts";
import { EDGE, RADIUS, SPACE, useColors } from "./look.ts";
import { PersonFace } from "./person-face.tsx";
import { commentsQuery } from "./queries.ts";
import { RichText } from "./rich.tsx";
import { Button, Loading, Note, Notice, Pick, Problem, Row, Words } from "./ui.tsx";

type Audience = Thread["audience"];
const READERS: Record<Audience, { mark: string; button: string }> = {
  internal: { mark: "Team only", button: "Comment to the team" },
  client: { mark: "Client sees this", button: "Comment to the client" },
};

interface TalkProps {
  org: string;
  view: ProjectView;
  task: string;
  me: string;
  named: Named[];
  /** The comment that a push led to. */
  at: string | undefined;
}

export function Talk({ org, view, task, me, named, at }: TalkProps) {
  const list = useInfiniteQuery(commentsQuery(org, task));
  const [audience, setAudience] = useState<Audience>("internal");
  const [unseen, setUnseen] = useState<Named[]>([]);
  const speaks = view.actions.includes("can_comment_internal");
  const threads = list.data?.pages.flatMap((p) => p.items) ?? [];
  // A comment from long ago is some pages down
  const there = !at || threads.some((t) => t.id === at || t.replies.some((r) => r.id === at));
  const { hasNextPage, isFetching, fetchNextPage } = list;
  useEffect(() => {
    if (!there && hasNextPage && !isFetching) void fetchNextPage();
  }, [there, hasNextPage, isFetching, fetchNextPage]);
  const reload = () => queries.invalidateQueries({ queryKey: ["comments", org, task] });
  const send =
    (to: { task_id: string; audience: Audience } | { reply_to: string }) =>
    async (body: RichTextDoc, key: string) => {
      const made = await data(
        api.POST("/v1/orgs/{org_id}/comments", {
          params: { path: { org_id: org }, header: { "idempotency-key": key } },
          body: { ...to, body },
        }),
      );
      setUnseen(made.cannot_see);
      await reload();
    };
  if (!list.data)
    return list.error ? (
      <Problem>The comments did not load.</Problem>
    ) : (
      <Loading what="the comments" />
    );
  return (
    <>
      {speaks && (
        <Compose
          draft={task}
          label="New comment"
          button={READERS[audience].button}
          named={named}
          onSend={send({ task_id: task, audience })}
        >
          {view.client_id !== null && (
            <Pick
              label="Who sees it"
              value={audience}
              choices={[
                { id: "internal", text: "Only your team" },
                { id: "client", text: "Your team and the client" },
              ]}
              onChange={setAudience}
            />
          )}
        </Compose>
      )}
      {unseen.length > 0 && (
        <Notice>
          <Words>
            Not told: {unseen.map((n) => n.name).join(", ")}. They cannot open this project.
          </Words>
        </Notice>
      )}
      {!there && !hasNextPage && <Note>The comment you came for was deleted.</Note>}
      {threads.length === 0 && !speaks && <Note>No comments yet.</Note>}
      {threads.map((t) => (
        <OneThread
          key={t.id}
          {...{ org, me, named, at, speaks, reload }}
          thread={t}
          onReply={send({ reply_to: t.id })}
        />
      ))}
      {hasNextPage && (
        <Button disabled={isFetching} onPress={() => void fetchNextPage()}>
          Show older comments
        </Button>
      )}
    </>
  );
}

interface OneThreadProps {
  org: string;
  thread: Thread;
  me: string;
  named: Named[];
  at: string | undefined;
  speaks: boolean;
  reload: () => Promise<unknown>;
  onReply: (body: RichTextDoc, key: string) => Promise<unknown>;
}

function OneThread({ org, thread, me, named, at, speaks, reload, onReply }: OneThreadProps) {
  const [replying, setReplying] = useState(false);
  const shared = { org, me, named, at, reload };
  return (
    <View style={{ gap: SPACE.small }}>
      <Comment
        {...shared}
        comment={thread}
        badge={
          <Note strong tone={thread.audience === "client" ? "accent" : "ink2"}>
            {READERS[thread.audience].mark}
          </Note>
        }
      />
      {thread.replies.map((r) => (
        <View key={r.id} style={{ marginLeft: 20 }}>
          <Comment {...shared} comment={r} />
        </View>
      ))}
      {speaks && thread.body && (
        <View style={{ marginLeft: 20 }}>
          {replying ? (
            <Compose
              draft={thread.id}
              label="Reply"
              button={thread.audience === "client" ? "Reply to the client" : "Reply to the team"}
              named={named}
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

interface CommentProps {
  org: string;
  comment: CommentView;
  me: string;
  named: Named[];
  at: string | undefined;
  reload: () => Promise<unknown>;
  badge?: ReactNode;
}

function Comment({ org, comment: c, me, named, at, reload, badge }: CommentProps): ReactNode {
  const colors = useColors();
  const [editing, setEditing] = useState(false);
  const { busy, problem, run } = useAction();
  const path = { org_id: org, comment_id: c.id };
  if (!c.body)
    return (
      <View
        style={{
          padding: SPACE.base,
          borderRadius: RADIUS.card,
          backgroundColor: colors.raised,
          boxShadow: EDGE.raised(colors),
        }}
      >
        <Note>This comment was deleted.</Note>
      </View>
    );
  // Lists and the like were written on the web, and are changed there
  const plain = c.may_edit ? toWords(c.body, c.named) : null;
  if (editing && plain !== null)
    return (
      <Compose
        draft={`edit ${c.id}`}
        label="Change your comment"
        button="Save"
        start={plain}
        named={[...named, ...c.named.filter((n) => !named.some((o) => o.id === n.id))]}
        onSend={async (body) => {
          await data(
            api.PATCH("/v1/orgs/{org_id}/comments/{comment_id}", {
              params: { path, header: { "if-match": ifMatch(c.version) } },
              body: { body },
            }),
          );
          await reload();
        }}
        onClose={() => setEditing(false)}
      />
    );
  const remove = () =>
    Alert.alert("Delete this comment?", "This cannot be undone.", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Delete",
        style: "destructive",
        onPress: () =>
          void run(async () => {
            await api.DELETE("/v1/orgs/{org_id}/comments/{comment_id}", { params: { path } });
            await reload();
          }),
      },
    ]);
  return (
    <View
      style={[
        {
          gap: SPACE.small,
          padding: SPACE.base,
          borderRadius: RADIUS.card,
          backgroundColor: colors.raised,
          boxShadow:
            c.id === at
              ? `0 0 0 2px ${colors.accent}, ${EDGE.raised(colors)}`
              : EDGE.raised(colors),
        },
      ]}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.small }}>
        <PersonFace id={c.author_id} name={c.author || "Someone"} />
        <View style={{ flex: 1 }}>
          <Note>
            <Note strong tone="ink">
              {c.author_id === me ? "You" : c.author}
            </Note>
            , {when(c.created_at)}
            {c.edited_at && ", edited"}
          </Note>
          {badge}
        </View>
      </View>
      <RichText doc={c.body} named={c.named} />
      <Problem>{problem}</Problem>
      {(plain !== null || c.may_delete) && (
        <Row>
          {plain !== null && (
            <Button kind="quiet" onPress={() => setEditing(true)}>
              Change
            </Button>
          )}
          {c.may_delete && (
            <Button kind="quiet" disabled={busy} onPress={remove}>
              Delete
            </Button>
          )}
        </Row>
      )}
    </View>
  );
}
