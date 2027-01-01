/** A status that someone began and has not posted, so that it is still there when they come back from
 * looking something up. It stays in this tab of the browser, and goes when they sign out. */
import type { Health } from "@stratum/ui";

export interface Begun {
  health: Health;
  reason: string;
  /** The request to AI that the text began with. */
  drafted: string | null;
}

export const NOTHING: Begun = { health: "on_track", reason: "", drafted: null };

const PREFIX = "status ";
const HEALTHS: unknown[] = ["on_track", "at_risk", "off_track"] satisfies Health[];
/** Some browsers store nothing, or are full. Then it is there until the page is loaded again. */
const held = new Map<string, Begun>();

function stored(of: string): Begun {
  try {
    const found = JSON.parse(sessionStorage.getItem(PREFIX + of) ?? "null") as Begun | null;
    if (!found || !HEALTHS.includes(found.health) || typeof found.reason !== "string")
      return NOTHING;
    const { health, reason, drafted } = found;
    return { health, reason, drafted: typeof drafted === "string" ? drafted : null };
  } catch {
    return NOTHING;
  }
}

/** `of`: whose it is, and for which project. */
export const readStatus = (of: string): Begun => held.get(of) ?? stored(of);

export function keepStatus(of: string, now: Begun): void {
  const empty = !now.reason && now.health === NOTHING.health;
  if (empty) held.delete(of);
  else held.set(of, now);
  try {
    if (empty) sessionStorage.removeItem(PREFIX + of);
    else sessionStorage.setItem(PREFIX + of, JSON.stringify(now));
  } catch {
    // See `held`
  }
}

export function forgetStatuses(): void {
  held.clear();
  try {
    for (const key of Object.keys(sessionStorage))
      if (key.startsWith(PREFIX)) sessionStorage.removeItem(key);
  } catch {
    // Then nothing was stored either
  }
}
