/** Days and moments in words, in the way this phone writes them. */
import { day } from "@stratum/shared/day";
import { plusDays } from "@stratum/shared/weeks";

export { today } from "@stratum/shared/day";

export const onDay = (d: string) => day.format(new Date(d));
export const span = (week: string) => `${onDay(week)} to ${onDay(plusDays(week, 6))}`;

const weekday = new Intl.DateTimeFormat(undefined, {
  weekday: "long",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
export const spoken = (d: string) => weekday.format(new Date(d));

const moment = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
export const when = (at: string) => moment.format(new Date(at));
