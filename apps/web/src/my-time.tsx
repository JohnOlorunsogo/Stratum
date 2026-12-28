/** What someone worked in a week, and sending it off for approval. */
import { data, type Week } from "@stratum/api-client";
import { day, today } from "@stratum/shared/day";
import { mondayOf, plusDays } from "@stratum/shared/weeks";
import { Button, Dialog, Notice } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useAction } from "./action.ts";
import { api, meQuery, queries } from "./data.ts";
import { Empty, Page, Problem } from "./parts.tsx";
import { Loading } from "./project.tsx";
import { reloadTime, weekQuery } from "./time.ts";
import { LogTime } from "./time-form.tsx";
import { sayTime, TimeLines, total } from "./time-lines.tsx";
import { Ruler, spoken } from "./week-ruler.tsx";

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
      <div className="week-bar">
        <nav className="week-nav" aria-label="Weeks">
          <Link
            to="/o/$org/time"
            params={params}
            search={{ week: plusDays(week, -7) }}
            className="button-link"
          >
            Week before
          </Link>
          <h2>
            {short(week)} to {short(plusDays(week, 6))}
          </h2>
          <Link
            to="/o/$org/time"
            params={params}
            search={{ week: plusDays(week, 7) }}
            className="button-link"
          >
            Week after
          </Link>
          {week !== thisWeek && (
            <Link to="/o/$org/time" params={params} className="button-link">
              This week
            </Link>
          )}
        </nav>
        {found.data && (
          <Button
            kind="primary"
            tip="Write hours down by hand, or start a timer"
            onPress={() => setAdding(days.includes(now) ? now : week)}
          >
            Log time
          </Button>
        )}
      </div>
      {found.data ? (
        <>
          <div className="week-pane">
            <Ruler week={found.data} now={now} />
            <Standing org={org} week={found.data} />
          </div>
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
            <Empty scene="time-none" title="No time this week yet">
              <p>Log what you worked, or start a timer on a task.</p>
            </Empty>
          )}
          <Dialog title="Log time" isOpen={adding !== null} onClose={() => setAdding(null)}>
            {adding && <LogTime org={org} day={adding} onSaved={() => setAdding(null)} />}
          </Dialog>
        </>
      ) : (
        <Loading what="your time" />
      )}
    </Page>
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
          <Button
            kind="primary"
            isDisabled={busy}
            tip="Sends this week to those who lead or manage each project"
            onPress={() => void act("submit")}
          >
            Submit week
          </Button>
        )}
        {mine && (
          <Button
            isDisabled={busy}
            tip="Nobody can approve it until you submit it again. Approved time stays approved"
            onPress={() => void act("withdraw")}
          >
            Withdraw to change it
          </Button>
        )}
      </div>
      <Problem>{problem}</Problem>
    </div>
  );
}
