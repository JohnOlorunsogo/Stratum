/** What someone worked in a week, and sending it off for approval. */
import { data, type Week } from "@stratum/api-client";
import { Button, Dialog, Notice } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useAction } from "./action.ts";
import { api, meQuery, queries } from "./data.ts";
import { day, today } from "./day.ts";
import { Page, Problem } from "./parts.tsx";
import { Loading } from "./project.tsx";
import { reloadTime, weekQuery } from "./time.ts";
import { LogTime } from "./time-form.tsx";
import { sayTime, TimeLines, total } from "./time-lines.tsx";
import { mondayOf, plusDays } from "./weeks.ts";

const weekday = new Intl.DateTimeFormat(undefined, {
  weekday: "long",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const spoken = (d: string) => weekday.format(new Date(d));
const short = (d: string) => day.format(new Date(d));

export function MyTime({ org, week }: { org: string; week: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  const found = useQuery(weekQuery(org, week));
  const [adding, setAdding] = useState<string | null>(null);
  if (found.error && !found.data) throw found.error;
  const now = today();
  const days = Array.from({ length: 7 }, (_, n) => plusDays(week, n));
  const thisWeek = mondayOf(now);
  const params = { org };
  return (
    <Page title="My time">
      <nav className="week-nav" aria-label="Weeks">
        <Link to="/o/$org/time" params={params} search={{ week: plusDays(week, -7) }}>
          Week before
        </Link>
        <h2>
          {short(week)} to {short(plusDays(week, 6))}
        </h2>
        <Link to="/o/$org/time" params={params} search={{ week: plusDays(week, 7) }}>
          Week after
        </Link>
        {week !== thisWeek && (
          <Link to="/o/$org/time" params={params}>
            This week
          </Link>
        )}
      </nav>
      {found.data ? (
        <>
          <Ruler days={days} week={found.data} now={now} />
          <Standing org={org} week={found.data} />
          {days.map((d) => {
            const entries = found.data.entries.filter((e) => e.worked_on === d);
            if (entries.length === 0) return null;
            return (
              <section key={d} className="time-day" aria-label={spoken(d)}>
                <h3>
                  {spoken(d)} <span className="work-count">{sayTime(total(entries))}</span>
                </h3>
                <TimeLines
                  org={org}
                  me={me.user.id}
                  entries={entries}
                  label={`Time on ${spoken(d)}`}
                />
              </section>
            );
          })}
          {found.data.entries.length === 0 && (
            <div className="empty">
              <h2>No time this week yet</h2>
              <p>Log what you worked, or start a timer on a task.</p>
            </div>
          )}
          <Dialog title="Log time" isOpen={adding !== null} onClose={() => setAdding(null)}>
            {adding && <LogTime org={org} day={adding} onSaved={() => setAdding(null)} />}
          </Dialog>
          <div className="week-add">
            <Button onPress={() => setAdding(days.includes(now) ? now : week)}>Log time</Button>
          </div>
        </>
      ) : (
        <Loading what="your time" />
      )}
    </Page>
  );
}

/** The week as a ruler: a bar for each day, against an eight-hour mark. */
function Ruler({ days, week, now }: { days: string[]; week: Week; now: string }) {
  const by = days.map((d) => total(week.entries.filter((e) => e.worked_on === d)));
  const most = Math.max(10 * 3600, ...by);
  const share = (secs: number) => `${(100 * Math.max(0, secs)) / most}%`;
  return (
    <div className="ruler">
      <ol aria-label="Hours by day">
        {days.map((d, i) => (
          <li key={d} data-today={d === now || undefined}>
            <span className="visually-hidden">{spoken(d)}: </span>
            <span className="ruler-hours">{by[i] ? sayTime(by[i] as number) : "0"}</span>
            <span className="ruler-bar" aria-hidden="true">
              <span className="ruler-fill" style={{ height: share(by[i] as number) }} />
              <span className="ruler-mark" style={{ bottom: share(8 * 3600) }} />
            </span>
            <span className="ruler-day" aria-hidden="true">
              {spoken(d).slice(0, 3)}
            </span>
          </li>
        ))}
      </ol>
      <p className="ruler-total">
        <span className="ruler-sum">{sayTime(total(week.entries))}</span>
        <span className="quiet">
          {sayTime(total(week.entries.filter((e) => e.billable)))} billable
        </span>
      </p>
    </div>
  );
}

/** Where the week stands with the people who approve it. */
function Standing({ org, week }: { org: string; week: Week }) {
  const { busy, problem, run } = useAction();
  const path = { org_id: org, week_on: week.week_on };
  const open = week.entries.filter((e) => e.state === "open");
  const sent = week.timesheets.filter((s) => s.state === "submitted");
  // What an approver put right stays with the approvers
  const mine = week.entries.some((e) => e.state === "submitted" && e.created_by === e.user_id);
  const back = week.timesheets.filter((s) => s.state === "returned");
  const approved = week.timesheets.filter((s) => s.state === "approved");
  const act = (what: "submit" | "withdraw") =>
    run(async () => {
      const now = await data(
        what === "submit"
          ? api.POST("/v1/orgs/{org_id}/weeks/{week_on}/submit", { params: { path } })
          : api.POST("/v1/orgs/{org_id}/weeks/{week_on}/withdraw", { params: { path } }),
      );
      queries.setQueryData(weekQuery(org, week.week_on).queryKey, now);
      await reloadTime(org);
    });
  const names = (some: Week["timesheets"]) =>
    some.map((s) => s.project?.name ?? "a project you left").join(", ");
  if (week.entries.length === 0 && back.length === 0) return null;
  return (
    <div className="stack week-standing">
      {back.map((s) => (
        <Notice key={s.id} tone="problem">
          <p>
            <strong>{s.project?.name ?? "A project"} came back.</strong> {s.reason}
          </p>
        </Notice>
      ))}
      <div className="row">
        <p role="status">
          {open.length > 0 && `${sayTime(total(open))} not submitted. `}
          {sent.length > 0 && `Waiting for approval: ${names(sent)}. `}
          {approved.length > 0 && `Approved: ${names(approved)}.`}
        </p>
        {open.length > 0 && (
          <Button kind="primary" isDisabled={busy} onPress={() => void act("submit")}>
            Submit week
          </Button>
        )}
        {mine && (
          <Button isDisabled={busy} onPress={() => void act("withdraw")}>
            Withdraw to change it
          </Button>
        )}
      </div>
      <Problem>{problem}</Problem>
    </div>
  );
}
