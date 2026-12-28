/** The parts of the two dashboards. Each is one chart in one material, and most can be read as a
 * table too. */
import type { Dashboard, DashboardMoney, PlanView, ToDo } from "@stratum/api-client";
import { day, today } from "@stratum/shared/day";
import { plusDays } from "@stratum/shared/weeks";
import { Button, HealthMark, Point, Progress } from "@stratum/ui";
import { Glyph } from "@stratum/ui/art";
import { Link } from "@tanstack/react-router";
import { type CSSProperties, type ReactNode, useState } from "react";
import {
  ago,
  byCurrency,
  countOf,
  daysSince,
  doneOf,
  inOrder,
  STAND_NAMES,
  type Stand,
  sayAge,
  sayHours,
  scaleTo,
  share,
  standOf,
} from "./dashboard-words.ts";
import { saySize } from "./file-words.ts";
import { sayMoney } from "./numbers.ts";
import { PLANS, sayStanding } from "./plan-words.ts";

const onDay = (date: string) => day.format(new Date(date));
const weekday = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  day: "numeric",
  timeZone: "UTC",
});
/** The custom properties a bar is drawn from. */
const vars = (values: Record<`--${string}`, string | number>) => values as CSSProperties;
/** So many bars can be told apart at a glance. The table has them all. */
const FEW = 6;

interface PaneProps {
  id: string;
  title: string;
  about?: ReactNode;
  /** The same figures as rows. The first one has the heads. */
  table?: [string[], ReactNode[][]];
  children: ReactNode;
}

export function Pane({ id, title, about, table, children }: PaneProps) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="dash-pane" id={id} aria-labelledby={`${id}-title`} tabIndex={-1}>
      <header>
        <div>
          <h2 id={`${id}-title`}>{title}</h2>
          {about && <p className="dash-note">{about}</p>}
        </div>
        {table && table[1].length > 0 && (
          <Button kind="quiet" onPress={() => setAsTable(!asTable)}>
            {asTable ? "Chart" : "Table"}
            <span className="visually-hidden"> of {title.toLowerCase()}</span>
          </Button>
        )}
      </header>
      {table && asTable ? <Rows head={table[0]} rows={table[1]} /> : children}
    </section>
  );
}

function Rows({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="dash-table">
      <table>
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([first, ...rest], i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: names can be the same, and rows stay put
            <tr key={i}>
              <th scope="row">{first}</th>
              {rest.map((cell, n) => (
                <td key={head[n + 1]}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type Material =
  "plan" | "rest" | "time" | "time-rest" | "money" | "client" | "done" | "warn" | "danger";
const paint = (m: Material) =>
  ["done", "warn", "danger"].includes(m) ? `var(--${m})` : `var(--chart-${m})`;

function Key({ items }: { items: [Material | "tick", string][] }) {
  return (
    <ul className="dash-key">
      {items.map(([m, text]) => (
        <li key={text}>
          {m === "tick" ? (
            <span className="dash-tick" />
          ) : (
            <span className="dash-swatch" style={{ background: paint(m) }} />
          )}
          {text}
        </li>
      ))}
    </ul>
  );
}

interface BarProps {
  name: ReactNode;
  /** All it says, a line each. */
  tip: string;
  /** Shares of the full width, from 0 to 100. */
  parts: [Material, number][];
  /** A line across it, such as what was available. */
  mark?: number;
  end: ReactNode;
}

function Bar({ name, tip, parts, mark, end }: BarProps) {
  return (
    <li className="dash-bar">
      <span className="dash-bar-name">{name}</span>
      <Point text={tip} className="dash-line">
        {parts
          .filter(([, width]) => width > 0)
          .map(([m, width]) => (
            <i key={m} style={{ width: `${width}%`, background: paint(m) }} />
          ))}
        {mark !== undefined && <u style={{ left: `${mark}%` }} />}
      </Point>
      <b>{end}</b>
    </li>
  );
}

const Nothing = ({ children }: { children: ReactNode }) => (
  <p className="dash-nothing">{children}</p>
);

// --- the work ---------------------------------------------------------------

export function StandMark({ stand }: { stand: Stand }) {
  if (stand !== "no_news" && stand !== "resting") return <HealthMark health={stand} />;
  return (
    <span className="status" data-health={stand}>
      <svg
        width="14"
        height="14"
        viewBox="0 0 14 14"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        aria-hidden="true"
      >
        <circle
          cx="7"
          cy="7"
          r="5.25"
          strokeDasharray={stand === "no_news" ? "2 2.1" : undefined}
        />
        <path d={stand === "no_news" ? "M4.8 7h4.4" : "M5.6 5v4M8.4 5v4"} />
      </svg>
      {STAND_NAMES[stand]}
    </span>
  );
}

const STATUS: Record<string, string> = { planned: "Planned", on_hold: "On hold" };
const FIRST = 8;

interface ProjectsProps {
  org: string;
  projects: NonNullable<Dashboard["projects"]>;
  /** Null when budgets are not shown here. Undefined while they are on their way. */
  budgets: DashboardMoney["budgets"] | undefined;
}

export function ProjectsPane({ org, projects, budgets }: ProjectsProps) {
  const [all, setAll] = useState(false);
  const ordered = inOrder(projects);
  const used = new Map(budgets?.map((b) => [b.project_id, b]));
  const withMoney = budgets !== null;
  const shown = all ? ordered : ordered.slice(0, FIRST);
  return (
    <Pane id="dash-projects" title="Projects">
      <div className="dash-table dash-projects" data-money={withMoney || undefined}>
        <table>
          <thead>
            <tr>
              <th scope="col">
                Project <span className="visually-hidden">and client</span>
              </th>
              <th scope="col">Health</th>
              <th scope="col">Done</th>
              {withMoney && <th scope="col">Budget used</th>}
              <th scope="col">Late</th>
              <th scope="col">With client</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((p) => {
              const stand = standOf(p);
              const done = doneOf(p);
              const budget = used.get(p.id);
              return (
                <tr key={p.id}>
                  <th scope="row">
                    <Link to="/o/$org/p/$project/overview" params={{ org, project: p.id }}>
                      {p.name}
                    </Link>
                    <span className="dash-note">{p.client ?? "Our own"}</span>
                  </th>
                  <td>
                    {stand === "resting" ? (
                      <span className="status" data-health="resting">
                        {STATUS[p.status]}
                      </span>
                    ) : (
                      <StandMark stand={stand} />
                    )}
                  </td>
                  <td data-label="Done">
                    {done === null ? (
                      <span className="dash-note">No tasks</span>
                    ) : (
                      <Meter
                        value={done}
                        material="plan"
                        {...(p.gone === null ? {} : { mark: p.gone })}
                        tip={[
                          p.name,
                          `${p.tasks_done} of ${countOf(p.tasks, "task")} done`,
                          ...(p.gone === null ? [] : [`${p.gone}% of the time gone`]),
                        ].join("\n")}
                      />
                    )}
                  </td>
                  {withMoney && (
                    <td data-label="Budget used">
                      {budget ? (
                        <Meter
                          value={budget.percent}
                          material={budget.percent >= 90 ? "danger" : "money"}
                          tip={[
                            p.name,
                            `${budget.percent}% of the budget used`,
                            ...(budget.currency !== null &&
                            budget.used_minor !== null &&
                            budget.amount_minor !== null
                              ? [
                                  `${sayMoney(budget.used_minor, budget.currency)} of ${sayMoney(budget.amount_minor, budget.currency)}`,
                                ]
                              : []),
                          ].join("\n")}
                        />
                      ) : (
                        <span className="dash-note">{budgets ? "No budget" : "…"}</span>
                      )}
                    </td>
                  )}
                  <td data-label="Late" data-none={p.late === 0 || undefined}>
                    {p.late}
                  </td>
                  <td data-label="With client" data-none={p.waiting === 0 || undefined}>
                    {p.waiting}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="dash-foot">
        <Key
          items={[
            ["plan", "Tasks done"],
            ["tick", "Time gone. A bar short of the line is behind"],
          ]}
        />
        {ordered.length > FIRST && (
          <Button kind="quiet" onPress={() => setAll(!all)}>
            {all ? "Show fewer" : `Show all ${ordered.length}`}
          </Button>
        )}
      </div>
    </Pane>
  );
}

interface MeterProps {
  value: number;
  material: "plan" | "money" | "danger";
  mark?: number;
  tip: string;
}

function Meter({ value, material, mark, tip }: MeterProps) {
  return (
    <span className="dash-meter" data-bad={material === "danger" || undefined}>
      <Point
        text={tip}
        className="dash-track"
        style={vars({ "--track": `var(--chart-${material === "plan" ? "plan" : "money"}-track)` })}
      >
        <i style={{ width: `${Math.min(value, 100)}%`, background: paint(material) }} />
        {mark !== undefined && <u style={{ left: `calc(${mark}% - 1px)` }} />}
      </Point>
      <b>{value}%</b>
    </span>
  );
}

export function WeeksPane({ weeks }: { weeks: NonNullable<Dashboard["weeks"]> }) {
  const lines = scaleTo(Math.max(...weeks.flatMap((w) => [w.finished, w.added])));
  const top = lines.at(-1) as number;
  const some = weeks.some((w) => w.finished + w.added > 0);
  return (
    <Pane
      id="dash-weeks"
      title="Tasks finished and added"
      about="By week, in all projects. The last week is not over"
      table={[
        ["Week of", "Finished", "Added"],
        some ? weeks.map((w) => [onDay(w.week_on), w.finished, w.added]) : [],
      ]}
    >
      {some ? (
        <>
          <div className="dash-columns">
            {lines.map((n) => (
              <span key={n} className="dash-grid-line" style={{ bottom: `${(100 * n) / top}%` }}>
                <em>{n.toLocaleString()}</em>
              </span>
            ))}
            {weeks.map((w, i) => (
              <Point
                key={w.week_on}
                className="dash-week"
                text={`Week of ${onDay(w.week_on)}\n${w.finished} finished\n${w.added} added`}
              >
                <i style={{ height: `${(100 * w.finished) / top}%`, background: paint("plan") }} />
                <i style={{ height: `${(100 * w.added) / top}%`, background: paint("rest") }} />
                {i % 2 === 0 && <em>{onDay(w.week_on)}</em>}
              </Point>
            ))}
          </div>
          <Key
            items={[
              ["plan", "Finished"],
              ["rest", "Added"],
            ]}
          />
        </>
      ) : (
        <Nothing>No task was finished or added in the last 12 weeks.</Nothing>
      )}
    </Pane>
  );
}

const WEEK_NAMES = ["This week", "Next week", "In 2 weeks", "In 3 weeks", "In 4 weeks"];
const IN_A_WEEK = 4;

interface MilestonesProps {
  org: string;
  monday: string;
  milestones: NonNullable<Dashboard["milestones"]>;
}

export function MilestonesPane({ org, monday, milestones }: MilestonesProps) {
  const now = today();
  return (
    <Pane id="dash-milestones" title="Milestones ahead">
      <ol className="dash-ahead">
        {WEEK_NAMES.map((name, i) => {
          const first = plusDays(monday, 7 * i);
          const last = plusDays(first, 6);
          const here = milestones.filter((m) => m.due_on >= first && m.due_on <= last);
          return (
            <li key={name}>
              <h3>
                {name}
                <span className="dash-note">
                  {onDay(first)} to {onDay(last)}
                </span>
              </h3>
              {here.length === 0 ? (
                <p className="dash-note">None</p>
              ) : (
                <ul>
                  {here.slice(0, IN_A_WEEK).map((m) => (
                    <li key={m.id} data-client={m.needs_approval || undefined}>
                      <Link
                        to="/o/$org/p/$project"
                        params={{ org, project: m.project_id }}
                        search={{ task: m.id }}
                      >
                        {m.title}
                      </Link>
                      <span className="dash-note">
                        {m.project}
                        {m.due_on < now && `, was due ${onDay(m.due_on)}`}
                      </span>
                    </li>
                  ))}
                  {here.length > IN_A_WEEK && (
                    <li className="dash-note dash-more">and {here.length - IN_A_WEEK} more</li>
                  )}
                </ul>
              )}
            </li>
          );
        })}
      </ol>
      {milestones.some((m) => m.needs_approval) && (
        <Key
          items={[
            ["plan", "Ours to reach"],
            ["client", "The client has to approve it"],
          ]}
        />
      )}
    </Pane>
  );
}

export function WaitingPane({ waiting }: { waiting: NonNullable<Dashboard["waiting"]> }) {
  const lines = waiting.map((w) => ({
    ...w,
    name: w.client ?? "No client",
    days: daysSince(w.since),
  }));
  const most = Math.max(1, ...lines.map((w) => w.days));
  return (
    <Pane
      id="dash-waiting"
      title="Waiting for clients"
      about="How long the oldest question has waited"
      table={[
        ["Client", "Answers awaited", "Oldest"],
        lines.map((w) => [w.name, w.count, sayAge(w.days)]),
      ]}
    >
      {lines.length === 0 ? (
        <Nothing>No client owes you an answer.</Nothing>
      ) : (
        <>
          <ul className="dash-bars">
            {lines.slice(0, FEW).map((w) => (
              <Bar
                key={w.client_id ?? ""}
                name={w.name}
                parts={[["client", Math.max(2, (100 * w.days) / most)]]}
                tip={`${w.name}\n${countOf(w.count, "answer")} awaited\nThe oldest ${w.days ? `for ${sayAge(w.days)}` : "since today"}`}
                end={sayAge(w.days)}
              />
            ))}
          </ul>
          <Others n={lines.length - FEW} one="client" />
        </>
      )}
    </Pane>
  );
}

const Others = ({ n, one }: { n: number; one: string }) =>
  n > 0 && <p className="dash-note dash-more">and {countOf(n, one)} more, in the table</p>;

// --- the team ---------------------------------------------------------------

/** Those in no team, or in one that is too small to show by itself. */
const teamName = (team: string | null, of: number) => team ?? (of === 1 ? "Everyone" : "Others");

export function HoursPane({ hours }: { hours: NonNullable<Dashboard["hours"]> }) {
  const teams = hours.teams.map((t) => ({
    ...t,
    name: teamName(t.team, hours.teams.length),
    worked: t.billable_seconds + t.other_seconds,
  }));
  const most = Math.max(1, ...teams.flatMap((t) => [t.available_seconds, t.worked]));
  const part = (secs: number) => (100 * secs) / most;
  return (
    <Pane
      id="dash-hours"
      title="Hours by team"
      about="Last 4 weeks, as a share of the hours available. Never by person"
      table={[
        ["Team", "Billable", "Not billable", "Available"],
        teams.map((t) => [
          t.name,
          `${sayHours(t.billable_seconds)} h`,
          `${sayHours(t.other_seconds)} h`,
          `${sayHours(t.available_seconds)} h`,
        ]),
      ]}
    >
      {teams.length === 0 ? (
        <Nothing>Hours show once there are 3 people, so that nobody stands alone here.</Nothing>
      ) : teams.every((t) => t.worked + t.available_seconds === 0) ? (
        <Nothing>No hours were logged in the last 4 weeks.</Nothing>
      ) : (
        <>
          <ul className="dash-bars">
            {teams.map((t) => (
              <Bar
                key={t.name}
                name={t.name}
                parts={[
                  ["time", part(t.billable_seconds)],
                  ["time-rest", part(t.other_seconds)],
                ]}
                {...(t.available_seconds ? { mark: part(t.available_seconds) } : {})}
                tip={`${t.name}, ${countOf(t.people, "person", "people")}\n${sayHours(t.billable_seconds)} h billable\n${sayHours(t.other_seconds)} h not billable\n${sayHours(t.available_seconds)} h available`}
                end={t.available_seconds ? `${share(t.worked, t.available_seconds)}%` : "–"}
              />
            ))}
          </ul>
          <Key
            items={[
              ["time", "Billable"],
              ["time-rest", "Not billable"],
              ["tick", "Available"],
            ]}
          />
        </>
      )}
    </Pane>
  );
}

export function SheetsPane({ sheets }: { sheets: NonNullable<Dashboard["timesheets"]> }) {
  const teams = sheets.map((t) => ({
    ...t,
    name: teamName(t.team, sheets.length),
    all: t.approved + t.submitted + t.not_sent,
  }));
  return (
    <Pane
      id="dash-timesheets"
      title="Timesheets of last week"
      about="How many of those with time in them are approved"
      table={[
        ["Team", "Approved", "Waiting", "Not sent", "No time"],
        teams.map((t) => [t.name, t.approved, t.submitted, t.not_sent, t.no_time]),
      ]}
    >
      {teams.length === 0 ? (
        <Nothing>These show once there are 3 people, so that nobody stands alone here.</Nothing>
      ) : (
        <>
          <ul className="dash-bars">
            {teams.map((t) => (
              <Bar
                key={t.name}
                name={t.name}
                parts={[
                  ["time", (100 * t.approved) / (t.all || 1)],
                  ["time-rest", (100 * t.submitted) / (t.all || 1)],
                  ["danger", (100 * t.not_sent) / (t.all || 1)],
                ]}
                tip={`${t.name}\n${t.approved} approved\n${t.submitted} waiting for approval\n${t.not_sent} not sent\n${t.no_time} without any time`}
                end={t.all ? `${t.approved} of ${t.all}` : "No time"}
              />
            ))}
          </ul>
          <Key
            items={[
              ["time", "Approved"],
              ["time-rest", "Waiting"],
              ["danger", "Not sent"],
            ]}
          />
        </>
      )}
    </Pane>
  );
}

export function PresencePane({ presence }: { presence: NonNullable<Dashboard["presence"]> }) {
  const { days, teams } = presence;
  return (
    <Pane id="dash-presence" title="Who is here this week">
      {days.length === 0 ? (
        <Nothing>There are no working days this week.</Nothing>
      ) : (
        <>
          <div className="dash-table dash-here">
            <table>
              <thead>
                <tr>
                  <th scope="col">
                    <span className="visually-hidden">Team</span>
                  </th>
                  {days.map((d) => (
                    <th key={d.day} scope="col">
                      {weekday.format(new Date(d.day))}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {teams.map((t) => (
                  <tr key={t.team ?? ""}>
                    <th scope="row">{teamName(t.team, teams.length)}</th>
                    {days.map((d, i) => {
                      const here = t.here[i] ?? 0;
                      if (d.holiday !== null)
                        return (
                          <td key={d.day} data-holiday="">
                            {d.holiday || "Holiday"}
                          </td>
                        );
                      return (
                        <td
                          key={d.day}
                          style={vars({ "--here": `${(100 * here) / t.people}%` })}
                          data-few={here * 2 < t.people || undefined}
                        >
                          {here}
                          <span> of {t.people}</span>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="dash-key">
            <li>
              <span className="dash-swatch dash-few" />
              Fewer than half are here
            </li>
          </ul>
        </>
      )}
    </Pane>
  );
}

const WAYS = [
  ["passkey", "done", "Passkey", "Nothing to remember or to steal"],
  ["app", "time", "Password and code", "Safe. A passkey is quicker"],
  ["single_sign_on", "plan", "Your own system", "It decides what else to ask for"],
  ["weak", "danger", "Password alone", ""],
] as const;

export function SignInPane({ ways }: { ways: NonNullable<Dashboard["sign_in"]> }) {
  const shown = WAYS.filter(([key]) => ways[key] > 0);
  const all = shown.reduce((n, [key]) => n + ways[key], 0);
  return (
    <Pane id="dash-sign-in" title="How people sign in">
      <div className="dash-parts">
        {shown.map(([key, m, name]) => (
          <Point
            key={key}
            className="dash-part"
            style={{ flexGrow: ways[key], background: paint(m) }}
            text={`${name}\n${ways[key]} of ${countOf(all, "person", "people")}`}
          >
            {ways[key]}
          </Point>
        ))}
      </div>
      <ul className="dash-ways">
        {shown.map(([key, m, name, about]) => (
          <li key={key}>
            <span className="dash-swatch" style={{ background: paint(m) }} />
            <span>
              {name}
              <span className="dash-note">
                {about ||
                  (ways.required
                    ? "They cannot open the organization until they add a second step"
                    : "A second step would keep others out of their account")}
              </span>
            </span>
            <b>{ways[key]}</b>
          </li>
        ))}
      </ul>
    </Pane>
  );
}

const TASKS: Record<
  ToDo["kind"],
  {
    one: string;
    many: string;
    about: (t: ToDo) => string;
    to: "people" | "projects" | "api-keys";
    button: string;
  }
> = {
  join_requests: {
    one: "person asks to join",
    many: "people ask to join",
    about: (t) => (t.at ? `The oldest asked ${ago(daysSince(t.at))}` : ""),
    to: "people",
    button: "Answer",
  },
  locked: {
    one: "person is locked out",
    many: "people are locked out",
    about: () => "They need you to get back in",
    to: "people",
    button: "See who",
  },
  weak: {
    one: "person signs in with a password alone",
    many: "people sign in with a password alone",
    about: () => "A passkey or a code would keep others out",
    to: "people",
    button: "See who",
  },
  no_lead: {
    one: "project has no lead",
    many: "projects have no lead",
    about: () => "Nobody can change their plan or people",
    to: "projects",
    button: "See which",
  },
  invitations: {
    one: "invitation ends soon or has ended",
    many: "invitations end soon or have ended",
    about: () => "They were not answered yet",
    to: "people",
    button: "Send again",
  },
  api_keys: {
    one: "API key ends soon",
    many: "API keys end soon",
    about: (t) => (t.at ? `The first on ${day.format(new Date(t.at))}` : ""),
    to: "api-keys",
    button: "See keys",
  },
};
const URGENCY = Object.keys(TASKS);

export function ToDoPane({ org, toDo }: { org: string; toDo: ToDo[] }) {
  const lines = toDo.toSorted((a, b) => URGENCY.indexOf(a.kind) - URGENCY.indexOf(b.kind));
  return (
    <Pane id="dash-to-do" title="To see to">
      {lines.length === 0 ? (
        <Nothing>Nothing waits for you here.</Nothing>
      ) : (
        <ul className="dash-to-do">
          {lines.map((t) => {
            const { one, many, about, to, button } = TASKS[t.kind];
            return (
              <li key={t.kind}>
                <b>{t.count}</b>
                <p>
                  {t.count === 1 ? one : many}
                  <span className="dash-note">{about(t)}</span>
                </p>
                <Link to={`/o/$org/${to}`} params={{ org }} className="button-link">
                  {button}
                  <span className="visually-hidden">: {many}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Pane>
  );
}

// --- money ------------------------------------------------------------------

export function ToBillPane({ org, bills }: { org: string; bills: DashboardMoney["to_bill"] }) {
  if (!bills) {
    return (
      <Pane id="dash-to-bill" title="Ready to bill">
        <Nothing>Adding it up…</Nothing>
      </Pane>
    );
  }
  const [main, ...others] = byCurrency(bills);
  const total = (lines: { amount_minor: number }[]) =>
    lines.reduce((n, b) => n + b.amount_minor, 0);
  const most = Math.max(1, ...(main?.[1].map((b) => b.amount_minor) ?? []));
  const name = (b: { client: string | null }) => b.client ?? "No client";
  return (
    <Pane
      id="dash-to-bill"
      title="Ready to bill"
      about="Approved hours and expenses, by client"
      table={[
        ["Client", "Ready to bill"],
        bills.map((b) => [name(b), sayMoney(b.amount_minor, b.currency)]),
      ]}
    >
      {main ? (
        <>
          <p className="dash-figure">{sayMoney(total(main[1]), main[0])}</p>
          {others.length > 0 && (
            <p className="dash-note">
              and {others.map(([c, lines]) => sayMoney(total(lines), c)).join(" and ")}
            </p>
          )}
          <ul className="dash-bars dash-bars-money">
            {main[1].slice(0, FEW - 1).map((b) => (
              <Bar
                key={b.client_id ?? ""}
                name={name(b)}
                parts={[["money", Math.max(0, (100 * b.amount_minor) / most)]]}
                tip={`${name(b)}\n${sayMoney(b.amount_minor, b.currency)} approved and not billed yet`}
                end={sayMoney(b.amount_minor, b.currency)}
              />
            ))}
          </ul>
          <Others n={main[1].length - (FEW - 1)} one="client" />
          <Link to="/o/$org/billing" params={{ org }} className="dash-link">
            Go to billing
          </Link>
        </>
      ) : (
        <Nothing>Everything that was approved is billed.</Nothing>
      )}
    </Pane>
  );
}

export function PlanPane({ org, plan }: { org: string; plan: PlanView }) {
  const lines = [
    { name: "People", ...plan.people, say: (n: number) => n.toLocaleString() },
    { name: "Files", ...plan.storage, say: saySize },
  ];
  return (
    <Pane id="dash-plan" title="Your plan">
      <div className="dash-plan">
        {lines.map((l) => (
          <div key={l.name}>
            <p>
              <span>{l.name}</span>
              <b>{l.most === null ? l.say(l.used) : `${l.say(l.used)} of ${l.say(l.most)}`}</b>
            </p>
            {l.most !== null && l.most > 0 && (
              <Progress label={l.name} value={Math.min(100, (100 * l.used) / l.most)} />
            )}
          </div>
        ))}
        <p>
          <span>{plan.sells ? PLANS[plan.plan] : "Everything"}</span>
          <b>{plan.sells ? sayStanding(plan) : "No end date"}</b>
        </p>
        <Link to="/o/$org/plan" params={{ org }} className="dash-link">
          See your plan
        </Link>
      </div>
    </Pane>
  );
}

export const LeftOut = ({ n }: { n: number }) =>
  n > 0 && (
    <p className="dash-left-out">
      <Glyph name="lock" size={16} />
      {n === 1
        ? "1 private project is not counted here, because you are not on it."
        : `${n} private projects are not counted here, because you are not on them.`}
    </p>
  );
