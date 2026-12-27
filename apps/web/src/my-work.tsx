/** The first screen: what someone has to do, in all their projects, the most urgent first. */
import { ApiError, type WorkItem } from "@stratum/api-client";
import { Button, StatusMark } from "@stratum/ui";
import { useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { meQuery, myWorkQuery, needsOwnerQuery, projectsQuery, useLiveWork } from "./data.ts";
import { day, today } from "./day.ts";
import { type Horizon, horizon, readyFirst } from "./horizon.ts";
import { LiveNote, Loading } from "./project.tsx";
import { PRIORITY } from "./task-words.tsx";

const HORIZONS: [Horizon, string][] = [
  ["overdue", "Overdue"],
  ["today", "Today"],
  ["week", "This week"],
  ["later", "Later"],
  ["someday", "No date"],
];
/** A group longer than this starts folded. */
const FIRST = 50;

export function MyWork({ org }: { org: string }) {
  useLiveWork(org);
  const { data: me } = useSuspenseQuery(meQuery);
  const { data: projects } = useSuspenseQuery(projectsQuery(org));
  const work = useQuery(myWorkQuery(org));
  // Access can end while the page is open. Then what is on screen must go too.
  const ended = work.error instanceof ApiError && work.error.status === 404;
  if (work.error && (ended || !work.data)) throw work.error;
  if (!work.data) return <Loading what="your work" />;
  const now = today();
  const groups = Map.groupBy(work.data, (t) => horizon(t.due_on, now));
  return (
    <section className="sheet" aria-labelledby="page-title">
      <title>My Work · Stratum</title>
      <header className="sheet-head">
        <h1 id="page-title">My Work</h1>
        <LiveNote />
      </header>
      {work.data.length === 0 &&
        (projects.length === 0 ? (
          <NoProjects org={org} />
        ) : (
          <div className="empty">
            <h2>Nothing to do</h2>
            <p>Open tasks you own or help with appear here.</p>
          </div>
        ))}
      {HORIZONS.map(([id, title]) => {
        const tasks = groups.get(id);
        return (
          tasks && <Group key={id} org={org} id={id} title={title} tasks={tasks} me={me.user.id} />
        );
      })}
      <NeedsOwner org={org} />
    </section>
  );
}

function NoProjects({ org }: { org: string }) {
  return (
    <div className="empty">
      <h2>No projects yet</h2>
      <p>Projects you create or are added to appear here.</p>
      <p>
        <Link to="/o/$org/projects" params={{ org }}>
          See all projects
        </Link>
      </p>
    </div>
  );
}

interface GroupProps {
  org: string;
  id: Horizon;
  title: string;
  tasks: WorkItem[];
  me: string;
}

function Group({ org, id, title, tasks, me }: GroupProps) {
  const [all, setAll] = useState(false);
  const sorted = readyFirst(tasks);
  const shown = all ? sorted : sorted.slice(0, FIRST);
  return (
    <section className="work-group" data-horizon={id} aria-labelledby={`work-${id}`}>
      <h2 id={`work-${id}`}>
        {title} <span className="work-count">{tasks.length}</span>
      </h2>
      <Work org={org} tasks={shown} title={title} me={me} />
      {shown.length < tasks.length && (
        <Button kind="quiet" onPress={() => setAll(true)}>
          Show all {tasks.length}
        </Button>
      )}
    </section>
  );
}

function NeedsOwner({ org }: { org: string }) {
  const list = useInfiniteQuery(needsOwnerQuery(org));
  const tasks = list.data?.pages.flatMap((p) => p.items) ?? [];
  if (tasks.length === 0) return null;
  return (
    <section className="work-group" aria-labelledby="work-unowned">
      <h2 id="work-unowned">Needs an owner</h2>
      <p className="quiet">Open tasks nobody has, in projects you lead or manage.</p>
      <Work org={org} tasks={tasks} title="Needs an owner" me={null} />
      {list.hasNextPage && (
        <Button
          kind="quiet"
          isDisabled={list.isFetchingNextPage}
          onPress={() => void list.fetchNextPage()}
        >
          Show more
        </Button>
      )}
    </section>
  );
}

/** "Waits for WEB-3 Draw and 2 more" */
function sayWaits({ project_code, waits_for: [first, ...more] }: WorkItem): string {
  const rest = more.length > 0 ? ` and ${more.length} more` : "";
  return `Waits for ${project_code}-${first?.number} ${first?.title}${rest}`;
}

interface WorkProps {
  org: string;
  tasks: WorkItem[];
  title: string;
  /** Marks tasks that belong to someone else. Null where nobody has them. */
  me: string | null;
}

function Work({ org, tasks, title, me }: WorkProps) {
  return (
    <ul className="work" aria-label={title}>
      {tasks.map((t) => (
        <li key={t.id}>
          <Link
            to="/o/$org/p/$project"
            params={{ org, project: t.project_id }}
            search={{ task: t.id }}
            className="work-item"
          >
            <span className="code">
              {t.project_code}-{t.number}
            </span>
            <span className="work-what">
              <span className="title">{t.title}</span>{" "}
              {t.priority < 2 && <span className="tag">{PRIORITY[t.priority]}</span>}{" "}
              {me !== null && t.owner_id !== me && <span className="tag">Helping</span>}
              <span className="quiet under">{t.project_name}</span>
              {t.waits_for.length > 0 && <span className="under waits">{sayWaits(t)}</span>}
            </span>
            <StatusMark category={t.status.category} name={t.status.name} />
            <span className="work-due">{t.due_on && day.format(new Date(t.due_on))}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
