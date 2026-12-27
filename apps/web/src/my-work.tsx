/** The first screen: what someone has to do, in all their projects, the most urgent first. */
import { ApiError, type WorkItem } from "@stratum/api-client";
import { day, today } from "@stratum/shared/day";
import { type Horizon, horizon, readyFirst } from "@stratum/shared/horizon";
import { mondayOf } from "@stratum/shared/weeks";
import { Button, StatusMark } from "@stratum/ui";
import { useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { Happenings } from "./activity.tsx";
import { meQuery, myWorkQuery, needsOwnerQuery, projectsQuery, useLiveWork } from "./data.ts";
import { LiveNote, Loading } from "./project.tsx";
import { recentQuery } from "./talk-data.ts";
import { PRIORITY } from "./task-words.tsx";
import { weekQuery } from "./time.ts";
import { Ruler } from "./week-ruler.tsx";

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
      <div className="my-work">
        <div>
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
              tasks && (
                <Group key={id} org={org} id={id} title={title} tasks={tasks} me={me.user.id} />
              )
            );
          })}
          <NeedsOwner org={org} />
        </div>
        <aside aria-label="Your week">
          <ThisWeek org={org} now={now} />
          <Recent org={org} me={me.user.id} />
        </aside>
      </div>
    </section>
  );
}

/** Their hours of this week. */
function ThisWeek({ org, now }: { org: string; now: string }) {
  const { data: week } = useQuery(weekQuery(org, mondayOf(now)));
  return (
    <section className="work-group" aria-labelledby="work-hours">
      <h2 id="work-hours">Hours this week</h2>
      {week && <Ruler week={week} now={now} />}
      <Link to="/o/$org/time" params={{ org }}>
        Go to my time
      </Link>
    </section>
  );
}

function Recent({ org, me }: { org: string; me: string }) {
  const { data: found } = useQuery(recentQuery(org));
  const places = new Map(found?.map((h) => [h.project_id, h]));
  return (
    <section className="work-group" aria-labelledby="work-recent">
      <h2 id="work-recent">Recent activity</h2>
      {found?.length === 0 && (
        <p className="quiet">What happens in the projects you are on appears here.</p>
      )}
      {found && found.length > 0 && (
        <Happenings
          org={org}
          items={found}
          me={me}
          codeOf={(p) => places.get(p)?.project_code ?? ""}
          nameOf={(p) => places.get(p)?.project_name ?? ""}
        />
      )}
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
