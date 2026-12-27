import type { Week } from "@stratum/api-client";
import { plusDays } from "@stratum/shared/weeks";
import { sayTime, total } from "./time-lines.tsx";

const weekday = new Intl.DateTimeFormat(undefined, {
  weekday: "long",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
/** "Monday, 9 Mar" */
export const spoken = (d: string) => weekday.format(new Date(d));

/** The week as a ruler: a bar for each day, against an eight-hour mark. */
export function Ruler({ week, now }: { week: Week; now: string }) {
  const days = Array.from({ length: 7 }, (_, n) => plusDays(week.week_on, n));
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
