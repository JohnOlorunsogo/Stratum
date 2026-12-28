/** The first screen: what someone has to do, in all their projects, the most urgent first. */
import { ApiError, type Week, type WorkItem } from "@stratum/api-client";
import { day, today } from "@stratum/shared/day";
import { type Horizon, horizon, readyFirst } from "@stratum/shared/horizon";
import { mondayOf } from "@stratum/shared/weeks";
import { Button, Help, StatusMark, Tip } from "@stratum/ui";
import { Core } from "@stratum/ui/art";
import { useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { Happenings } from "./activity.tsx";
import { meQuery, myWorkQuery, needsOwnerQuery, projectsQuery, useLiveWork } from "./data.ts";
import { Empty } from "./parts.tsx";
import { LiveNote, Loading } from "./project.tsx";
import { recentQuery } from "./talk-data.ts";
import { PRIORITY } from "./task-words.tsx";
import { weekQuery } from "./time.ts";
import { sayTime, total } from "./time-lines.tsx";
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
  const now = today();
  const { data: week } = useQuery(weekQuery(org, mondayOf(now)));
  // Access can end while the page is open. Then what is on screen must go too.
  const ended = work.error instanceof ApiError && work.error.status === 404;
  if (work.error && (ended || !work.data)) throw work.error;
  if (!work.data) return <Loading what="your work" />;
  const groups = Map.groupBy(work.data, (t) => horizon(t.due_on, now));
  const overdueCount = groups.get("overdue")?.length ?? 0;
  const dueWeekCount = (groups.get("today")?.length ?? 0) + (groups.get("week")?.length ?? 0);

  return (
    <section className="sheet" aria-labelledby="page-title">
      <title>My Work · Stratum</title>
      <header className="sheet-head">
        <h1 id="page-title">My Work</h1>
        <LiveNote />
      </header>
      {work.data.length > 0 && (
        <div className="work-hero">
          <dl className="work-figures">
            <div data-danger={overdueCount > 0 || undefined}>
              <dt>Overdue</dt>
              <dd>{overdueCount}</dd>
            </div>
            <div>
              <dt>
                <span className="named">
                  Due this week
                  <Help>From today until Sunday. What is overdue is counted apart</Help>
                </span>
              </dt>
              <dd>{dueWeekCount}</dd>
            </div>
            <div>
              <dt>Worked this week</dt>
              <dd className="work-hours-value">{week ? sayTime(total(week.entries)) : "\u00a0"}</dd>
            </div>
          </dl>
          <div className="work-hero-core" aria-hidden="true">
            <Core size={152} settle="my-work" />
          </div>
        </div>
      )}
      <div className="my-work">
        <div className="work-main">
          {work.data.length === 0 &&
            (projects.length === 0 ? (
              <NoProjects org={org} />
            ) : (
              <Empty scene="work-clear" title="Nothing to do">
                <p>Open tasks you own or help with appear here.</p>
              </Empty>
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
          <ThisWeek org={org} now={now} week={week} />
          <Recent org={org} me={me.user.id} />
        </aside>
      </div>
    </section>
  );
}

/** Their hours of this week. */
function ThisWeek({ org, now, week }: { org: string; now: string; week: Week | undefined }) {
  return (
    <section className="work-side-pane" aria-labelledby="work-hours">
      <h2 id="work-hours">Hours this week</h2>
      {week && <Ruler week={week} now={now} />}
      <Tip text="Write down or change hours, and submit the week for approval">
        <Link to="/o/$org/time" params={{ org }}>
          Go to my time
        </Link>
      </Tip>
    </section>
  );
}

function Recent({ org, me }: { org: string; me: string }) {
  const { data: found } = useQuery(recentQuery(org));
  const places = new Map(found?.map((h) => [h.project_id, h]));
  return (
    <section className="work-side-pane" aria-labelledby="work-recent">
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
    <Empty scene="projects-none" title="No projects yet">
      <p>Projects you create or are added to appear here.</p>
      <p>
        <Link to="/o/$org/projects" params={{ org }}>
          See all projects
        </Link>
      </p>
    </Empty>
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
      <p className="quiet work-group-note">
        Open tasks nobody has, in projects you lead or manage.
      </p>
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
