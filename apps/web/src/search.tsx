/** Finding projects, tasks and comments by their words. Only what the person may open is found. */
import { data, type FoundComment } from "@stratum/api-client";
import { Button, SearchInput, StatusMark } from "@stratum/ui";
import { Glyph, type GlyphName } from "@stratum/ui/art";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { api } from "./data.ts";
import { isEnough, marked } from "./marked.ts";
import { Empty, Page, when } from "./parts.tsx";

/** Someone who types does not want an answer to every letter. */
const PAUSE = 200;

function useFound<T>(
  key: string[],
  q: string,
  ask: (
    query: { q: string; limit: number; cursor?: string },
    signal: AbortSignal,
  ) => Promise<{ items: T[]; next_cursor: string | null }>,
) {
  return useInfiniteQuery({
    queryKey: ["search", ...key, q],
    queryFn: ({ pageParam: cursor, signal }) =>
      ask({ q, limit: 10, ...(cursor ? { cursor } : {}) }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: isEnough(q),
    placeholderData: keepPreviousData,
    // What was found a while ago may say something else by now
    staleTime: 10_000,
  });
}

export function Search({ org, q }: { org: string; q: string }) {
  const navigate = useNavigate();
  const [typed, setTyped] = useState(q);
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => box.current?.focus(), []);
  useEffect(() => {
    if (typed.trim() === q) return;
    const wait = setTimeout(() => {
      void navigate({
        to: "/o/$org/search",
        params: { org },
        search: typed.trim() ? { q: typed.trim() } : {},
        replace: true,
      });
    }, PAUSE);
    return () => clearTimeout(wait);
  }, [typed, q, org, navigate]);

  const path = { org_id: org };
  const projects = useFound([org, "projects"], q, (query, signal) =>
    data(api.GET("/v1/orgs/{org_id}/search/projects", { params: { path, query }, signal })),
  );
  const tasks = useFound([org, "tasks"], q, (query, signal) =>
    data(api.GET("/v1/orgs/{org_id}/search/tasks", { params: { path, query }, signal })),
  );
  const comments = useFound([org, "comments"], q, (query, signal) =>
    data(api.GET("/v1/orgs/{org_id}/search/comments", { params: { path, query }, signal })),
  );
  const all = [projects, tasks, comments];
  const asked = isEnough(q);
  const failed = all.some((f) => f.isError);
  const settled = asked && all.every((f) => f.data && !f.isPlaceholderData);
  const none = settled && all.every((f) => f.data?.pages[0]?.items.length === 0);
  return (
    <Page title="Search">
      <search className="find-box">
        <SearchInput
          inputRef={box}
          label="Search projects, tasks and comments"
          value={typed}
          onChange={setTyped}
          maxLength={200}
        />
        <p className="field-hint">
          All words have to be there. The last one may be unfinished. A number such as WEB-12 works
          too.
        </p>
      </search>
      <div role="status" className={failed || none ? "find-none" : "visually-hidden"}>
        {failed && <p>The search did not work. Try again in a moment.</p>}
        {!failed && none && (
          <Empty scene="nothing-found" title={`Nothing with “${q}” that you can open.`} />
        )}
        {!failed && settled && !none && <p>Results are shown.</p>}
      </div>
      {asked && (
        <>
          <Results title="Projects" glyph="projects" found={projects} keyOf={(p) => p.id}>
            {(p) => (
              <>
                <Link to="/o/$org/p/$project" params={{ org, project: p.id }}>
                  <span className="code">{p.code}</span> <Marked text={p.name} q={q} />
                </Link>{" "}
                {p.archived && <span className="tag">Archived</span>}
                {p.excerpt && (
                  <p>
                    <Marked text={p.excerpt} q={q} />
                  </p>
                )}
              </>
            )}
          </Results>
          <Results title="Tasks" glyph="tasks" found={tasks} keyOf={(t) => t.id}>
            {(t) => (
              <>
                <Link
                  to="/o/$org/p/$project"
                  params={{ org, project: t.project_id }}
                  search={{ task: t.id }}
                >
                  <span className="code">
                    {t.project_code}-{t.number}
                  </span>{" "}
                  <Marked text={t.title} q={q} />
                </Link>
                {t.excerpt && (
                  <p>
                    <Marked text={t.excerpt} q={q} />
                  </p>
                )}
                <p className="quiet find-where">
                  {t.project_name} <StatusMark category={t.status.category} name={t.status.name} />
                </p>
              </>
            )}
          </Results>
          <Results title="Comments" glyph="activity" found={comments} keyOf={(c) => c.id}>
            {(c) => (
              <>
                <AboutLink org={org} found={c} />
                <p>
                  <Marked text={c.excerpt} q={q} />
                </p>
                <p className="quiet">
                  {c.author || "Someone"} · {when(c.created_at)} · {c.project_name}
                </p>
              </>
            )}
          </Results>
        </>
      )}
    </Page>
  );
}

/** Set in ink, not in color: a line under it, as one marks a word on paper. */
function Marked({ text, q }: { text: string; q: string }) {
  return marked(text, q).map((p) => (p.found ? <mark key={p.at}>{p.text}</mark> : p.text));
}

function AboutLink({ org, found: c }: { org: string; found: FoundComment }) {
  const params = { org, project: c.project_id };
  if (c.about === "project") {
    return (
      <Link to="/o/$org/p/$project/activity" params={params} search={{ comment: c.id }}>
        <span className="code">{c.project_code}</span> {c.project_name}
      </Link>
    );
  }
  if (c.about === "file") {
    const search = { file: c.about_id, comment: c.id };
    return (
      <Link to="/o/$org/p/$project/files" params={params} search={search}>
        {c.title}
      </Link>
    );
  }
  return (
    <Link to="/o/$org/p/$project" params={params} search={{ task: c.about_id, comment: c.id }}>
      <span className="code">
        {c.project_code}-{c.number}
      </span>{" "}
      {c.title}
    </Link>
  );
}

interface ResultsProps<T> {
  title: string;
  glyph: GlyphName;
  found: {
    data: { pages: { items: T[] }[] } | undefined;
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    fetchNextPage: () => unknown;
  };
  keyOf: (item: T) => string;
  children: (item: T) => ReactNode;
}

function Results<T>({ title, glyph, found, keyOf, children }: ResultsProps<T>) {
  const items = found.data?.pages.flatMap((p) => p.items) ?? [];
  if (items.length === 0) return null;
  return (
    <section className="found" aria-label={title}>
      <h2>
        <Glyph name={glyph} size={18} />
        {title}
      </h2>
      <ul>
        {items.map((item) => (
          <li key={keyOf(item)}>{children(item)}</li>
        ))}
      </ul>
      {found.hasNextPage && (
        <Button
          kind="quiet"
          isDisabled={found.isFetchingNextPage}
          onPress={() => void found.fetchNextPage()}
          aria-label={`Show more ${title.toLowerCase()}`}
        >
          Show more
        </Button>
      )}
    </section>
  );
}
