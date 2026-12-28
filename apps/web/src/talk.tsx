/** Comments in threads, each with a plain word on who reads them. */
import {
  type CommentMade,
  type CommentView,
  data,
  ifMatch,
  newKey,
  type ProjectView,
  type Thread,
} from "@stratum/api-client";
import {
  Button,
  Dialog,
  type Named,
  Notice,
  Pick,
  RichText,
  type RichTextDoc,
  saysAnything,
  withNames,
} from "@stratum/ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { type FormEvent, lazy, Suspense, useEffect, useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { api, queries } from "./data.ts";
import { Problem, Sure, when } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { commentsQuery, keyOf, type Place, reloadComments, useNameable } from "./talk-data.ts";

const Editor = lazy(() => import("@stratum/ui/editor").then((m) => ({ default: m.Editor })));

type Audience = Thread["audience"];
const READERS: Record<Audience, { mark: string; says: string; button: string }> = {
  internal: {
    mark: "Team only",
    says: "Only your team sees this. The client does not.",
    button: "Comment to the team",
  },
  client: {
    mark: "Client sees this",
    says: "The client sees this too.",
    button: "Comment to the client",
  },
};

/** Always in words, with a mark that differs in shape. */
const Readers = ({ audience }: { audience: Audience }) => (
  <span className="readers" data-audience={audience}>
    {READERS[audience].mark}
  </span>
);

/** Words not sent yet, by where they go. Kept while other pages are looked at. */
const drafts = new Map<string, RichTextDoc>();

interface TalkProps {
  org: string;
  view: ProjectView;
  place: Place;
  me: string;
  /** The comment that a link led to. */
  at?: string | undefined;
}

export function Talk({ org, view, place, me, at }: TalkProps) {
  const list = useInfiniteQuery(commentsQuery(org, place));
  const people = useNameable(org, view.id);
  const speaks = view.actions.includes("can_comment_internal");
  const shared = { org, view, me, people, speaks };
  // A comment from long ago is some pages down
  const threads = list.data?.pages.flatMap((p) => p.items) ?? [];
  const there = !at || threads.some((t) => t.id === at || t.replies.some((r) => r.id === at));
  const { hasNextPage, isFetching, fetchNextPage } = list;
  useEffect(() => {
    if (!there && hasNextPage && !isFetching) void fetchNextPage();
  }, [there, hasNextPage, isFetching, fetchNextPage]);
  if (list.isError && !list.data) return <p role="alert">The comments could not be loaded.</p>;
  if (!list.data) return <p role="status">Loading the comments</p>;
  return (
    <div className="talk">
      {speaks && <Start {...shared} place={place} />}
      {!there && !hasNextPage && (
        <Notice>
          <p>The comment you came for was deleted.</p>
        </Notice>
      )}
      {threads.length === 0 && !speaks && <p className="quiet">No comments yet.</p>}
      <ol className="threads" aria-label="Comments">
        {threads.map((t) => (
          <li key={t.id}>
            <OneThread {...shared} thread={t} at={at} />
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
  view: ProjectView;
  me: string;
  people: Named[];
  speaks: boolean;
}

function Start({ place, ...shared }: SharedProps & { place: Place }) {
  const key = keyOf(place);
  const [writing, setWriting] = useState(drafts.has(key));
  const [audience, setAudience] = useState<Audience>("internal");
  return (
    <Writing
      {...shared}
      draft={key}
      label="New comment"
      open="Write a comment"
      isOpen={writing}
      onOpen={setWriting}
      audience={audience}
      to={{ ...place, audience }}
    >
      {shared.view.client_id !== null && (
        <Pick
          label="Who sees it"
          help="It cannot be changed once sent. Replies are seen by the same people"
          value={audience}
          choices={[
            { id: "internal", text: "Only your team" },
            { id: "client", text: "Your team and the client" },
          ]}
          onChange={setAudience}
        />
      )}
    </Writing>
  );
}

function OneThread({
  thread,
  at,
  ...shared
}: SharedProps & { thread: Thread; at?: string | undefined }) {
  const [replying, setReplying] = useState(drafts.has(thread.id));
  return (
    <article className="thread" aria-label={`Comment by ${thread.author || "someone"}`}>
      <One {...shared} comment={thread} isTarget={at === thread.id} readers />
      {thread.replies.length > 0 && (
        <ol className="replies" aria-label="Replies">
          {thread.replies.map((r) => (
            <li key={r.id}>
              <One {...shared} comment={r} isTarget={at === r.id} />
            </li>
          ))}
        </ol>
      )}
      {shared.speaks && thread.body && (
        <Writing
          {...shared}
          draft={thread.id}
          label="Reply"
          open="Reply"
          isOpen={replying}
          onOpen={setReplying}
          audience={thread.audience}
          to={{ reply_to: thread.id }}
        />
      )}
    </article>
  );
}

// --- one comment --------------------------------------------------------------

interface OneProps extends SharedProps {
  comment: CommentView;
  isTarget: boolean;
  readers?: boolean;
}

function One({ org, view, me, people, comment, isTarget, readers }: OneProps) {
  const [doing, setDoing] = useState<"edit" | "delete" | "history" | null>(null);
  const [unseen, setUnseen] = useState<Named[]>([]);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (isTarget) box.current?.focus();
  }, [isTarget]);
  const { author, body } = comment;
  const who = comment.author_id === me ? "You" : author || "Someone who left";
  return (
    <div className="comment" ref={box} tabIndex={-1} data-target={isTarget || undefined}>
      <div className="comment-head">
        <PersonFace id={comment.author_id} name={author || who} />
        <p className="comment-by">
          <strong>{who}</strong> <span className="quiet">{when(comment.created_at)}</span>{" "}
          {readers && <Readers audience={comment.audience} />}
        </p>
      </div>
      {doing === "edit" && body !== null ? (
        <Edit
          {...{ org, comment, people }}
          onDone={(made) => {
            setDoing(null);
            if (made) setUnseen(made.cannot_see);
          }}
        />
      ) : (
        <div className="comment-card">
          {body === null ? (
            <p className="quiet">This comment was deleted.</p>
          ) : (
            <RichText doc={body} named={comment.named} />
          )}
        </div>
      )}
      <Unseen {...{ org, view, unseen }} onDone={() => setUnseen([])} />
      {body && doing !== "edit" && (
        <div className="comment-tools">
          {comment.edited_at && (
            <Button
              kind="quiet"
              tip="Shows what it said before each change"
              onPress={() => setDoing("history")}
            >
              Edited
            </Button>
          )}
          {comment.may_edit && (
            <Button kind="quiet" onPress={() => setDoing("edit")}>
              Edit
            </Button>
          )}
          {comment.may_delete && (
            <Button kind="quiet" onPress={() => setDoing("delete")}>
              Delete
            </Button>
          )}
        </div>
      )}
      <Dialog title="Earlier versions" isOpen={doing === "history"} onClose={() => setDoing(null)}>
        <Before org={org} id={comment.id} version={comment.version} />
      </Dialog>
      <Sure
        title="Delete this comment?"
        button="Delete comment"
        isOpen={doing === "delete"}
        onClose={() => setDoing(null)}
        onSure={async () => {
          await api.DELETE("/v1/orgs/{org_id}/comments/{comment_id}", {
            params: { path: { org_id: org, comment_id: comment.id } },
          });
          await reloadComments(org);
        }}
      >
        <p>
          Its words and earlier versions go for good. If someone replied, a mark that there was a
          comment stays.
        </p>
      </Sure>
    </div>
  );
}

function Before({ org, id, version }: { org: string; id: string; version: number }) {
  const { data: found, isError } = useQuery({
    queryKey: ["comments", org, "versions", id, version],
    queryFn: () =>
      data(
        api.GET("/v1/orgs/{org_id}/comments/{comment_id}/versions", {
          params: { path: { org_id: org, comment_id: id } },
        }),
      ),
  });
  if (isError) return <p role="alert">The earlier versions could not be loaded.</p>;
  if (!found) return <p role="status">Loading</p>;
  return (
    <ol className="history history-plain" aria-label="Earlier versions">
      {found.items.map((v) => (
        <li key={v.version}>
          <p className="quiet">{when(v.written_at)}</p>
          <RichText doc={v.body} named={v.named} />
        </li>
      ))}
    </ol>
  );
}

// --- writing ------------------------------------------------------------------

type To = (Place & { audience: Audience }) | { reply_to: string };

interface WritingProps extends SharedProps {
  /** Under which its unsent words are kept. */
  draft: string;
  label: string;
  /** On the button that opens it. */
  open: string;
  isOpen: boolean;
  onOpen: (open: boolean) => void;
  audience: Audience;
  to: To;
  children?: React.ReactNode;
}

function Writing(props: WritingProps) {
  const { org, view, people, draft, label, open, isOpen, onOpen, audience, to, children } = props;
  const [doc, setDoc] = useState<RichTextDoc | null>(drafts.get(draft) ?? null);
  const [unseen, setUnseen] = useState<Named[]>([]);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const ready = doc !== null && saysAnything(doc);
  const close = () => {
    drafts.delete(draft);
    setDoc(null);
    onOpen(false);
  };
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (!ready || busy) return;
    const body = { ...to, body: doc };
    const what = JSON.stringify(body);
    if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
    void run(async () => {
      const made = await data(
        api.POST("/v1/orgs/{org_id}/comments", {
          params: { path: { org_id: org }, header: { "idempotency-key": attempt.current.key } },
          body,
        }),
      );
      attempt.current = { what: "", key: "" };
      setUnseen(made.cannot_see);
      await reloadComments(org);
      close();
    });
  };
  return (
    <>
      <Unseen {...{ org, view, unseen }} onDone={() => setUnseen([])} />
      {isOpen ? (
        <form className="stack writing" onSubmit={send} aria-label={label}>
          {children}
          <Suspense fallback={<p role="status">Opening the editor</p>}>
            <Editor
              label={label}
              start={doc && (withNames(doc, people) as RichTextDoc)}
              people={people}
              onChange={(now) => {
                drafts.set(draft, now);
                setDoc(now);
              }}
            />
          </Suspense>
          <p className="who-reads" data-audience={audience} role="status">
            {READERS[audience].says}
          </p>
          <Problem>{problem}</Problem>
          <div className="row">
            <Button type="submit" kind="primary" isDisabled={busy || !ready}>
              {READERS[audience].button}
            </Button>
            <Button
              kind="quiet"
              tip="Throws your words away. If you only go to another page, they are kept"
              onPress={close}
            >
              Discard
            </Button>
          </div>
        </form>
      ) : (
        <Button
          kind={open === "Reply" ? "quiet" : "plain"}
          tip={
            open === "Reply"
              ? "Seen by the same people as the comment above"
              : "Name someone with an @, and they are told"
          }
          onPress={() => onOpen(true)}
        >
          {open}
        </Button>
      )}
    </>
  );
}

interface EditProps {
  org: string;
  comment: CommentView;
  people: Named[];
  onDone: (made: CommentMade | null) => void;
}

function Edit({ org, comment, people, onDone }: EditProps) {
  const [doc, setDoc] = useState<RichTextDoc>(comment.body as RichTextDoc);
  const [start] = useState(() => withNames(doc, [...comment.named, ...people]) as RichTextDoc);
  const against = useVersion(comment.version);
  const { busy, problem, run } = useAction();
  return (
    <form
      className="stack writing"
      aria-label="Edit comment"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const made = await against((version) =>
            data(
              api.PATCH("/v1/orgs/{org_id}/comments/{comment_id}", {
                params: {
                  path: { org_id: org, comment_id: comment.id },
                  header: { "if-match": ifMatch(version) },
                },
                body: { body: doc },
              }),
            ),
          );
          await reloadComments(org);
          onDone(made);
        });
      }}
    >
      <Suspense fallback={<p role="status">Opening the editor</p>}>
        <Editor label="Comment" start={start} people={people} onChange={setDoc} />
      </Suspense>
      <p className="who-reads" data-audience={comment.audience}>
        {READERS[comment.audience].says} What it said before stays readable to your team.
      </p>
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !saysAnything(doc)}>
          Save comment
        </Button>
        <Button kind="quiet" onPress={() => onDone(null)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** Says who was named and cannot read it. Naming someone never opens a project to them by itself. */
function Unseen(p: { org: string; view: ProjectView; unseen: Named[]; onDone: () => void }) {
  const { org, view, unseen, onDone } = p;
  const { busy, problem, run } = useAction();
  if (unseen.length === 0) return null;
  const names = unseen.map((n) => n.name).join(", ");
  const leads = view.actions.includes("can_manage");
  const add = () =>
    run(async () => {
      for (const { kind, id } of unseen)
        await api.POST("/v1/orgs/{org_id}/projects/{project_id}/members", {
          params: {
            path: { org_id: org, project_id: view.id },
            header: { "idempotency-key": newKey() },
          },
          body: { kind, id, role: "viewer" },
        });
      await queries.invalidateQueries({ queryKey: ["project", org, view.id] });
      onDone();
    });
  return (
    <Notice>
      <p>
        <strong>Not told: {names}.</strong> They cannot open this project
        {leads ? ". Add them as a viewer, and they can read this." : ", so ask a lead to add them."}
      </p>
      <Problem>{problem}</Problem>
      <div className="row">
        {leads && (
          <Button isDisabled={busy} onPress={() => void add()}>
            Add to project
          </Button>
        )}
        <Button kind="quiet" onPress={onDone}>
          {leads ? "Leave it" : "Close"}
        </Button>
      </div>
    </Notice>
  );
}
