/** Tasks on the days they are due, a month at a time. */
import type { ProjectView, Task } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Button, Dialog, StatusMark } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useMemo, useState } from "react";
import { planQuery } from "./plan.ts";
import { DAY_MS, type Day, dateOf, dayOf, monthFrom, weeksOf, worksOn } from "./timeline.ts";

interface Props {
  org: string;
  view: ProjectView;
  tasks: Task[];
  onOpen: (task: string) => void;
  empty: ReactNode;
}

/** More than this on one day are behind a button. */
const FEW = 4;
const words = (options: Intl.DateTimeFormatOptions) => {
  const format = new Intl.DateTimeFormat(undefined, { ...options, timeZone: "UTC" });
  return (n: Day) => format.format(new Date(n * DAY_MS));
};
const monthName = words({ month: "long", year: "numeric" });
const weekdayName = words({ weekday: "long" });
const weekdayShort = words({ weekday: "short" });
const fullDay = words({ weekday: "long", day: "numeric", month: "long" });

export function CalendarView({ org, view, tasks, onOpen, empty }: Props) {
  const { data: plan } = useQuery(planQuery(org, view.id));
  const now = dayOf(today());
  const [first, setFirst] = useState(() => monthFrom(now, 0));
  const [whole, setWhole] = useState<Day | null>(null);
  const due = useMemo(() => Map.groupBy(tasks, (t) => t.due_on), [tasks]);
  const works = useMemo(() => (plan ? worksOn(plan.working) : () => true), [plan]);
  const holidays = useMemo(
    () => new Map(plan?.working.holidays.map((h) => [h.day, h.name])),
    [plan],
  );
  const next = monthFrom(first, 1);
  const undated = due.get(null)?.length ?? 0;
  const on = (n: Day) => due.get(dateOf(n)) ?? [];
  if (tasks.length === 0) return empty;
  const line = (t: Task, chip = false) => {
    const status = view.statuses.find((s) => s.id === t.status_id);
    if (chip) {
      return (
        <li key={t.id}>
          <Button onPress={() => onOpen(t.id)}>
            {status && <StatusMark category={status.category} name={status.name} />}
            <span className="calendar-task-title">
              {t.milestone && <span aria-hidden="true">◆ </span>}
              {t.title}
              {t.milestone && <span className="visually-hidden">, milestone</span>}
            </span>
          </Button>
        </li>
      );
    }
    return (
      <li key={t.id}>
        <Button kind="quiet" onPress={() => onOpen(t.id)}>
          {t.milestone && <span aria-hidden="true">◆ </span>}
          {t.title}
          {t.milestone && <span className="visually-hidden">, milestone</span>}
        </Button>
        {status && <StatusMark category={status.category} name={status.name} />}
      </li>
    );
  };
  return (
    <div className="calendar">
      <div className="gantt-tools">
        <h2 aria-live="polite">{monthName(first)}</h2>
        <Button tip="The month before" onPress={() => setFirst(monthFrom(first, -1))}>
          Earlier
        </Button>
        <Button tip="Back to this month" onPress={() => setFirst(monthFrom(now, 0))}>
          Today
        </Button>
        <Button tip="The month after" onPress={() => setFirst(next)}>
          Later
        </Button>
      </div>
      <div className="calendar-pane">
        <table aria-label={`Tasks due in ${monthName(first)}`}>
          <thead>
            <tr>
              {(weeksOf(first)[0] ?? []).map((n) => (
                <th key={n} scope="col" abbr={weekdayName(n)}>
                  {weekdayShort(n)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {weeksOf(first).map((week) => (
              <tr key={week[0]}>
                {week.map((n) => {
                  const all = on(n);
                  const holiday = holidays.get(dateOf(n));
                  return (
                    <td
                      key={n}
                      data-off={works(n) ? undefined : ""}
                      data-outside={n < first || n >= next ? "" : undefined}
                      data-today={n === now ? "" : undefined}
                      data-empty={all.length === 0 ? "" : undefined}
                    >
                      <p className="calendar-day">
                        <time dateTime={dateOf(n)}>
                          <span aria-hidden="true">{new Date(n * DAY_MS).getUTCDate()}</span>
                          <span className="visually-hidden">{fullDay(n)}</span>
                        </time>
                        {n === now && <span className="visually-hidden">Today</span>}
                        {holiday && <span className="quiet">{holiday}</span>}
                      </p>
                      {all.length > 0 && <ul>{all.slice(0, FEW).map((t) => line(t, true))}</ul>}
                      {all.length > FEW && (
                        <Button kind="quiet" onPress={() => setWhole(n)}>
                          {all.length - FEW} more
                          <span className="visually-hidden"> on {fullDay(n)}</span>
                        </Button>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {undated > 0 && (
        <p className="quiet calendar-note">
          {undated === 1 ? "1 task has" : `${undated} tasks have`} no due date, so the calendar
          leaves {undated === 1 ? "it" : "them"} out.
        </p>
      )}
      <Dialog
        title={whole === null ? "" : fullDay(whole)}
        isOpen={whole !== null}
        onClose={() => setWhole(null)}
      >
        {whole !== null && <ul className="subtasks">{on(whole).map((t) => line(t))}</ul>}
      </Dialog>
    </div>
  );
}
