/** The conversation between a client and the team, about a project, a step or a file. */
import {
  data,
  ifMatch,
  newKey,
  type PortalComment,
  type PortalThread,
  type PortalView,
} from "@stratum/api-client";
import {
  Button,
  Face,
  Notice,
  RichText,
  type RichTextDoc,
  saysAnything,
  withNames,
} from "@stratum/ui";
import { infiniteQueryOptions, useInfiniteQuery } from "@tanstack/react-query";
import { type FormEvent, lazy, Suspense, useEffect, useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { api, queries } from "./data.ts";
import { Problem, Sure, when } from "./parts.tsx";

const Editor = lazy(() => import("@stratum/ui/editor").then((m) => ({ default: m.Editor })));

/** Empty when it is about the project. */
type Place = { task_id?: string; file_id?: string };

const talkQuery = (org_id: string, project_id: string, place: Place) =>
  infiniteQueryOptions({
    queryKey: ["portal", org_id, project_id, "comments", place],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/portal/projects/{project_id}/comments", {
          params: {
            path: { org_id, project_id },
            query: { ...place, limit: 30, ...(cursor ? { cursor } : {}) },
          },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    refetchInterval: 30_000,
  });

const reload = (org: string, project: string) =>
  queries.invalidateQueries({ queryKey: ["portal", org, project, "comments"] });

interface TalkProps {
  org: string;
  view: PortalView;
  place: Place;
  /** The message that a link led to. */
  at?: string | undefined;
}

export function PortalTalk({ org, view, place, at }: TalkProps) {
  const list = useInfiniteQuery(talkQuery(org, view.id, place));
  const threads = list.data?.pages.flatMap((p) => p.items) ?? [];
  const pictures = new Map(
    list.data?.pages.flatMap((p) => p.pictures.map((one) => [one.user_id, one.picture])),
  );
  const there = !at || threads.some((t) => t.id === at || t.replies.some((r) => r.id === at));
  const { hasNextPage, isFetching, fetchNextPage } = list;
  useEffect(() => {
    if (!there && hasNextPage && !isFetching) void fetchNextPage();
  }, [there, hasNextPage, isFetching, fetchNextPage]);
  if (list.isError && !list.data) return <p role="alert">The messages could not be loaded.</p>;
  if (!list.data) return <p role="status">Loading the messages</p>;
  const writes = view.acting && !view.archived;
  const shared = { org, project: view.id };
  return (
    <div className="talk">
      {writes && <Write {...shared} label="New message" open="Write a message" to={place} />}
      {!there && !hasNextPage && (
        <Notice>
          <p>The message you came for was deleted.</p>
        </Notice>
      )}
      {threads.length === 0 && <p className="quiet">No messages yet.</p>}
      <ol className="threads" aria-label="Messages">
        {threads.map((t) => (
          <li key={t.id}>
            <Thread {...shared} thread={t} at={at} writes={writes} pictures={pictures} />
          </li>
        ))}
      </ol>
      {hasNextPage && (
        <Button isDisabled={isFetching} onPress={() => void fetchNextPage()}>
          Show older
        </Button>
      )}
    </div>
  );
}

interface SharedProps {
  org: string;
  project: string;
}

interface ThreadProps extends SharedProps {
  thread: PortalThread;
  at: string | undefined;
  writes: boolean;
  /** Of those who wrote something, by their id. */
  pictures: Map<string, string>;
}

function Thread({ thread, at, writes, pictures, ...shared }: ThreadProps) {
  return (
    <article className="thread" aria-label={`Message by ${thread.author || "someone"}`}>
      <One
        {...shared}
        message={thread}
        isTarget={at === thread.id}
        picture={pictures.get(thread.author_id)}
      />
      {thread.replies.length > 0 && (
        <ol className="replies" aria-label="Replies">
          {thread.replies.map((r) => (
            <li key={r.id}>
              <One
                {...shared}
                message={r}
                isTarget={at === r.id}
                picture={pictures.get(r.author_id)}
              />
            </li>
          ))}
        </ol>
      )}
      {writes && thread.body && (
        <Write {...shared} label="Reply" open="Reply" to={{ reply_to: thread.id }} />
      )}
    </article>
  );
}

interface OneProps extends SharedProps {
  message: PortalComment;
  isTarget: boolean;
  picture: string | undefined;
}

function One({ org, project, message: m, isTarget, picture }: OneProps) {
  const [doing, setDoing] = useState<"edit" | "delete" | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (isTarget) box.current?.focus();
  }, [isTarget]);
  const who = m.author || "Someone who left";
  return (
    <div className="comment" ref={box} tabIndex={-1} data-target={isTarget || undefined}>
      <div className="comment-head">
        <Face name={who} size={30} picture={picture} />
        <p className="comment-by">
          <strong>{who}</strong>{" "}
          <span className="quiet">
            {when(m.created_at)}
            {m.edited_at && ", edited"}
          </span>
        </p>
      </div>
      {doing === "edit" && m.body !== null ? (
        <Edit org={org} project={project} message={m} onDone={() => setDoing(null)} />
      ) : (
        <div className="comment-card">
          {m.body === null ? (
            <p className="quiet">This message was deleted.</p>
          ) : (
            <RichText doc={m.body} named={m.named.map((n) => ({ kind: "user", ...n }))} />
          )}
        </div>
      )}
      {m.may_edit && doing !== "edit" && (
        <div className="comment-tools">
          <Button kind="quiet" onPress={() => setDoing("edit")}>
            Edit
          </Button>
          <Button kind="quiet" onPress={() => setDoing("delete")}>
            Delete
          </Button>
        </div>
      )}
      <Sure
        title="Delete this message?"
        button="Delete message"
        isOpen={doing === "delete"}
        onClose={() => setDoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/portal/projects/{project_id}/comments/{comment_id}", {
            params: { path: { org_id: org, project_id: project, comment_id: m.id } },
          });
          await reload(org, project);
        }}
      >
        <p>Its words go for good. If someone replied, a mark that there was a message stays.</p>
      </Sure>
    </div>
  );
}

interface WriteProps extends SharedProps {
  label: string;
  open: string;
  to: Place | { reply_to: string };
}

function Write({ org, project, label, open, to }: WriteProps) {
  const [doc, setDoc] = useState<RichTextDoc | null>(null);
  const [writing, setWriting] = useState(false);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const ready = doc !== null && saysAnything(doc);
  const close = () => {
    setDoc(null);
    setWriting(false);
  };
  if (!writing)
    return (
      <Button
        kind={open === "Reply" ? "quiet" : "plain"}
        tip="The team and everyone on your side can read what you write"
        onPress={() => setWriting(true)}
      >
        {open}
      </Button>
    );
  return (
    <form
      className="stack writing"
      aria-label={label}
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (!ready || busy) return;
        const body = { ...to, body: doc };
        const what = JSON.stringify(body);
        if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
        void run(async () => {
          await api.POST("/v1/orgs/{org_id}/portal/projects/{project_id}/comments", {
            params: {
              path: { org_id: org, project_id: project },
              header: { "idempotency-key": attempt.current.key },
            },
            body,
          });
          attempt.current = { what: "", key: "" };
          await reload(org, project);
          close();
        });
      }}
    >
      <Suspense fallback={<p role="status">Opening the editor</p>}>
        <Editor label={label} start={null} onChange={setDoc} />
      </Suspense>
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          type="submit"
          kind="primary"
          tip="You can still change or delete your message later"
          isDisabled={busy || !ready}
        >
          Send
        </Button>
        <Button
          kind="quiet"
          tip="Closes the box without sending. What you wrote is lost"
          onPress={close}
        >
          Discard
        </Button>
      </div>
    </form>
  );
}

interface EditProps extends SharedProps {
  message: PortalComment;
  onDone: () => void;
}

function Edit({ org, project, message, onDone }: EditProps) {
  const [doc, setDoc] = useState<RichTextDoc>(message.body as RichTextDoc);
  const against = useVersion(message.version);
  const { busy, problem, run } = useAction();
  return (
    <form
      className="stack writing"
      aria-label="Edit message"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        void run(async () => {
          await against((version) =>
            data(
              api.PATCH("/v1/orgs/{org_id}/portal/projects/{project_id}/comments/{comment_id}", {
                params: {
                  path: { org_id: org, project_id: project, comment_id: message.id },
                  header: { "if-match": ifMatch(version) },
                },
                body: { body: doc },
              }),
            ),
          );
          await reload(org, project);
          onDone();
        });
      }}
    >
      <Suspense fallback={<p role="status">Opening the editor</p>}>
        <Editor label="Message" start={withNames(doc, []) as RichTextDoc} onChange={setDoc} />
      </Suspense>
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !saysAnything(doc)}>
          Save message
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
