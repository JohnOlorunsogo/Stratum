/** How the whole organization stands. An owner asks whether the firm is healthy and where to step
 * in, so theirs begins with the projects in trouble. An administrator asks whether the team is set
 * up and safe, so theirs begins with what waits for them. */
import type { DashboardMoney, Dashboard as Figures } from "@stratum/api-client";
import { layoutApart } from "@stratum/shared/core-shape";
import { today } from "@stratum/shared/day";
import { mondayOf } from "@stratum/shared/weeks";
import { Button, Notice, Point } from "@stratum/ui";
import { CoreApart, Glyph } from "@stratum/ui/art";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { Fragment, type ReactNode, useState, useSyncExternalStore } from "react";
import { words } from "./action.ts";
import { dashboardMoneyQuery, dashboardQuery, type Whose } from "./dashboard-data.ts";
import {
  HoursPane,
  LeftOut,
  MilestonesPane,
  PlanPane,
  PresencePane,
  ProjectsPane,
  SheetsPane,
  SignInPane,
  StandMark,
  ToBillPane,
  ToDoPane,
  WaitingPane,
  WeeksPane,
} from "./dashboard-parts.tsx";
import { SharingDrawer } from "./dashboard-sharing.tsx";
import {
  countOf,
  daysSince,
  inOrder,
  needsLook,
  STAND_NAMES,
  STANDS,
  sayAge,
  sayHours,
  share,
  standOf,
  sums,
  whyLook,
} from "./dashboard-words.ts";
import { sayRoughly } from "./numbers.ts";
import { planQuery } from "./our-plan.tsx";
import { Empty } from "./parts.tsx";

const WIDE = matchMedia("(min-width: 1600px)");
const onWide = (tell: () => void) => {
  WIDE.addEventListener("change", tell);
  return () => WIDE.removeEventListener("change", tell);
};
/** There the parts stand in another order, for the eye and for the Tab key alike. */
const useWide = () => useSyncExternalStore(onWide, () => WIDE.matches);

interface Props {
  org: string;
  owns: boolean;
  /** An owner looks at the dashboard that administrators get. */
  asAdministrator: boolean;
}

export function Dashboard({ org, owns, asAdministrator }: Props) {
  const whose: Whose = owns && asAdministrator ? "administrators" : "own";
  const { data: now } = useSuspenseQuery(dashboardQuery(org, whose));
  const money = useQuery(dashboardMoneyQuery(org, whose));
  const navigate = useNavigate();
  const [choosing, setChoosing] = useState(false);
  const own = owns && whose === "own";
  return (
    <section className="sheet dash" aria-labelledby="page-title">
      <title>Dashboard · Stratum</title>
      <header className="sheet-head">
        <h1 id="page-title">Dashboard</h1>
        {own ? (
          <Button onPress={() => setChoosing(true)}>
            <Glyph name="settings" size={18} />
            What administrators see
          </Button>
        ) : (
          !owns && <p className="dash-note">The owners choose what is on this page</p>
        )}
      </header>
      {whose === "administrators" && (
        <div className="dash-preview" role="status">
          <p>This is what administrators see. Projects only you may open are counted here too.</p>
          <div className="row">
            <Button onPress={() => setChoosing(true)}>Change what they see</Button>
            <Button
              kind="primary"
              onPress={() => void navigate({ to: "/o/$org/dashboard", params: { org } })}
            >
              Back to your dashboard
            </Button>
          </div>
        </div>
      )}
      {money.error && !money.data && (
        <Notice tone="problem">
          <p>The budgets did not load. {words(money.error)}.</p>
          <Button onPress={() => void money.refetch()}>Try again</Button>
        </Notice>
      )}
      {own ? (
        <Owners org={org} now={now} money={money.data} />
      ) : (
        <Administrators org={org} now={now} money={money.data} />
      )}
      <LeftOut n={now.left_out} />
      {owns && (
        <SharingDrawer
          org={org}
          isOpen={choosing}
          onClose={() => setChoosing(false)}
          onLook={() => {
            setChoosing(false);
            void navigate({
              to: "/o/$org/dashboard",
              params: { org },
              search: { see: "administrators" },
            });
          }}
        />
      )}
    </section>
  );
}

interface SideProps {
  org: string;
  now: Figures;
  /** Undefined while it is on its way. */
  money: DashboardMoney | undefined;
}

function Owners({ org, now, money }: SideProps) {
  const wide = useWide();
  const { data: plan } = useQuery(planQuery(org));
  const monday = mondayOf(today());
  const { projects = [], weeks, waiting, hours, milestones, to_do } = now;
  const some = projects && projects.length > 0;
  const hero = some ? (
    <Hero now={now} money={money} />
  ) : (
    <div className="dash-pane">
      <Empty scene="projects-none" title="No project is under way">
        <p>Start one, and this page shows how it goes.</p>
        <Link to="/o/$org/new-project" params={{ org }}>
          New project
        </Link>
      </Empty>
    </div>
  );
  const list = some && (
    <ProjectsPane org={org} projects={projects} budgets={money ? money.budgets : undefined} />
  );
  const parts = {
    weeks: weeks && <WeeksPane weeks={weeks} />,
    waiting: waiting && <WaitingPane waiting={waiting} />,
    hours: hours && <HoursPane hours={hours} />,
    ahead: milestones && <MilestonesPane org={org} monday={monday} milestones={milestones} />,
    bill: <ToBillPane org={org} bills={money?.to_bill ?? null} />,
    plan: plan && <PlanPane org={org} plan={plan} />,
  };
  const first = to_do && to_do.length > 0 && <ToDoPane org={org} toDo={to_do} />;
  if (wide) {
    return (
      <>
        <div className="dash-row" data-fit="side">
          {hero}
          {parts.weeks}
        </div>
        {first}
        <div className="dash-row" data-fit={list ? "side" : "even"}>
          {list}
          <div className="dash-stack">
            {parts.waiting}
            {parts.hours}
          </div>
        </div>
        <div className="dash-row" data-fit="last">
          {parts.ahead}
          {parts.bill}
          {parts.plan}
        </div>
      </>
    );
  }
  return (
    <>
      {hero}
      {first}
      {list}
      <div className="dash-row" data-fit="first">
        {parts.weeks}
        {parts.waiting}
      </div>
      <div className="dash-row" data-fit="second">
        {parts.hours}
        {parts.ahead}
      </div>
      <div className="dash-row" data-fit="first">
        {parts.bill}
        {parts.plan}
      </div>
    </>
  );
}

/** What is off leaves no gap: the others move up. */
function Administrators({ org, now, money }: SideProps) {
  const wide = useWide();
  const monday = mondayOf(today());
  const list = now.projects && now.projects.length > 0 && (
    <ProjectsPane org={org} projects={now.projects} budgets={money ? money.budgets : null} />
  );
  const ahead = now.milestones && (
    <MilestonesPane org={org} monday={monday} milestones={now.milestones} />
  );
  const small: [string, ReactNode][] = [
    ["to do", now.to_do && <ToDoPane org={org} toDo={now.to_do} />],
    ["presence", now.presence && <PresencePane presence={now.presence} />],
    ["sign in", now.sign_in && <SignInPane ways={now.sign_in} />],
    ["timesheets", now.timesheets && <SheetsPane sheets={now.timesheets} />],
    ["weeks", now.weeks && <WeeksPane weeks={now.weeks} />],
    ["waiting", now.waiting && <WaitingPane waiting={now.waiting} />],
    ["hours", now.hours && <HoursPane hours={now.hours} />],
    ["to bill", money?.to_bill && <ToBillPane org={org} bills={money.to_bill} />],
  ];
  const left = small.filter(([, pane]) => pane);
  const take = (n: number) =>
    left.splice(0, n).map(([key, pane]) => <Fragment key={key}>{pane}</Fragment>);
  const row = (key: string, n: number) => {
    const panes = take(n);
    return (
      panes.length > 0 && (
        <div key={key} className="dash-row" data-count={panes.length}>
          {panes}
        </div>
      )
    );
  };
  const rows: ReactNode[] = [];
  if (wide) {
    rows.push(row("top", 3));
    if (list) {
      const beside = take(2);
      rows.push(
        <div key="projects" className="dash-row" data-fit={beside.length ? "side" : undefined}>
          {list}
          {beside.length > 0 && <div className="dash-stack">{beside}</div>}
        </div>,
      );
    }
    if (ahead) {
      const beside = take(1);
      rows.push(
        <div key="ahead" className="dash-row" data-fit={beside.length ? "side" : undefined}>
          {ahead}
          {beside}
        </div>,
      );
    }
    // Four are two and two, not three and a wide one
    while (left.length > 0) rows.push(row(`more ${left.length}`, left.length === 4 ? 2 : 3));
  } else {
    rows.push(row("top", 2));
    rows.push(row("safety", 2));
    if (list) rows.push(<Fragment key="projects">{list}</Fragment>);
    while (left.length > 0) rows.push(row(`more ${left.length}`, 2));
    if (ahead) rows.push(<Fragment key="ahead">{ahead}</Fragment>);
  }
  return <>{rows}</>;
}

const FILLS = {
  off_track: "var(--danger)",
  at_risk: "var(--warn)",
  no_news: "var(--ink-3)",
  on_track: "var(--done)",
  resting: "var(--chart-rest)",
};

/** How many projects need a look, beside the firm's own stack, pulled apart so that each layer can
 * say its figure. */
function Hero({ now, money }: { now: Figures; money: DashboardMoney | undefined }) {
  const projects = now.projects ?? [];
  const waiting = now.waiting ?? [];
  const need = projects.filter(needsLook).length;
  const [first] = inOrder(projects);
  const budgets = money?.budgets ?? [];
  const why = whyLook(
    first,
    budgets.find((b) => b.project_id === first?.id),
  );

  const [main, ...others] = sums(budgets);
  const count = (of: (p: (typeof projects)[number]) => number) =>
    projects.reduce((n, p) => n + of(p), 0);
  const [tasks, done, late] = [
    count((p) => p.tasks),
    count((p) => p.tasks_done),
    count((p) => p.late),
  ];
  const lateIn = projects.filter((p) => p.late > 0).length;
  const billable = now.hours?.billable_seconds ?? 0;
  const worked = billable + (now.hours?.other_seconds ?? 0);
  const awaited = waiting.reduce((n, w) => n + w.count, 0);
  const oldest = Math.max(0, ...waiting.map((w) => daysSince(w.since)));

  const layers = {
    // How many of the projects wait for nobody
    ...(awaited ? { approval: Math.min(1, awaited / Math.max(projects.length, 1)) } : {}),
    ...(main ? { budget: main.amount / main.of } : {}),
    ...(worked ? { time: billable / worked } : {}),
    ...(tasks ? { plan: done / tasks } : {}),
  };
  const { at } = layoutApart(layers);
  const facts: [string, string, string][] = [
    awaited
      ? [
          "#dash-waiting",
          `${countOf(awaited, "answer")} awaited`,
          `from clients, the oldest ${oldest ? `for ${sayAge(oldest)}` : "since today"}`,
        ]
      : ["#dash-waiting", "No answers awaited", "Nothing waits for a client"],
    main
      ? [
          "#dash-projects",
          `${sayRoughly(main.amount, main.currency)} of ${sayRoughly(main.of, main.currency)}`,
          others.length
            ? `of all budgets in ${main.currency} used. Others are in ${others.map((o) => o.currency).join(" and ")}`
            : "of all budgets used",
        ]
      : money
        ? ["#dash-projects", "No budgets in money", "Set one on the Budget page of a project"]
        : ["#dash-projects", "Budgets", "Adding them up…"],
    worked
      ? [
          "#dash-hours",
          `${sayHours(worked)} hours in 4 weeks`,
          `${share(billable, worked)}% of them billable`,
        ]
      : ["#dash-hours", "No hours to show", "Of the last 4 weeks"],
    tasks
      ? [
          "#dash-weeks",
          `${share(done, tasks)}% of tasks done`,
          late
            ? `${late === 1 ? "1 is" : `${late.toLocaleString()} are`} late, in ${countOf(lateIn, "project")}`
            : "None is late",
        ]
      : ["#dash-weeks", "No tasks yet", "In the projects that are under way"],
  ];

  return (
    <section className="dash-pane dash-hero" aria-label="How the firm stands">
      <div>
        <h2 className="dash-lead">
          <strong>{need}</strong>
          of {countOf(projects.length, "project")}{" "}
          {need === 1 || projects.length === 1 ? "needs" : "need"} a look
        </h2>
        <p className="dash-why">
          {why ??
            (projects.every((p) => standOf(p) === "resting")
              ? "None of them is under way."
              : "Every project that is under way is on track.")}
        </p>
        <div className="dash-parts">
          {STANDS.map((stand) => {
            const n = projects.filter((p) => standOf(p) === stand).length;
            return (
              n > 0 && (
                <Point
                  key={stand}
                  className="dash-part"
                  style={{ flexGrow: n, background: FILLS[stand] }}
                  text={`${STAND_NAMES[stand]}\n${n} of ${countOf(projects.length, "project")}`}
                >
                  <span data-stand={stand}>{n}</span>
                </Point>
              )
            );
          })}
        </div>
        <ul className="dash-key">
          {STANDS.filter((s) => projects.some((p) => standOf(p) === s)).map((stand) => (
            <li key={stand}>
              <StandMark stand={stand} />
            </li>
          ))}
        </ul>
      </div>
      <div className="dash-strata">
        <CoreApart layers={layers} />
        <ul>
          {facts.map(([to, says, more], i) => (
            <li key={to} style={{ top: `${100 * (at[i] ?? 0)}%` }}>
              <a href={to}>
                <strong>{says}</strong>
                <span>{more}</span>
              </a>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
