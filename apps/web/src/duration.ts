/** Durations as people write them. The API keeps seconds. */

const PART = /(\d+(?:[.,]\d+)?)\s*(h|m)[a-z]*\s*/gi;
const LONGEST = 2 ** 31 - 1;

/** "2h 30m", "1.5h", "90m" or "1:30". A bare number is hours. Undefined when it makes no sense. */
export function readDuration(typed: string): number | null | undefined {
  const text = typed.trim();
  if (!text) return null;
  const number = (s: string) => Number(s.replace(",", "."));
  let secs: number;
  const clock = /^(\d+):([0-5]\d)$/.exec(text);
  if (clock) secs = Number(clock[1]) * 3600 + Number(clock[2]) * 60;
  else if (/^\d+([.,]\d+)?$/.test(text)) secs = number(text) * 3600;
  else {
    if (text.replace(PART, "") !== "") return undefined;
    secs = 0;
    for (const [, amount, unit] of text.matchAll(PART)) {
      secs += number(amount as string) * (unit?.toLowerCase() === "h" ? 3600 : 60);
    }
  }
  return secs <= LONGEST ? Math.round(secs) : undefined;
}

export function sayDuration(secs: number): string {
  const minutes = Math.round(secs / 60);
  const [h, m] = [Math.floor(minutes / 60), minutes % 60];
  return [h > 0 && `${h}h`, (m > 0 || h === 0) && `${m}m`].filter(Boolean).join(" ");
}
