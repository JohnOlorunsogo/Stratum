import type { Config } from "./config.ts";
import { MINE } from "./protocol.ts";

export interface Who {
  user_id: string;
  session_id: string;
}
export type Answer =
  | { ok: true; seq: number; who: Who }
  /** Signed in, but not for this project. */
  | { ok: false }
  /** The session has ended, or the cookie ran out before the first question. */
  | { ok: "signed out" }
  | { ok: "unknown" };

/** One added colleague makes every screen of a project ask again, and a restart all screens at once.
 * Core has people to serve meanwhile. */
const MOST_AT_ONCE = 10;
let open = 0;
const line: (() => void)[] = [];
/** How many of these one session has. More than 50 projects on a few tabs is no person, and nobody
 * else should have to wait for them. */
const MOST_OF_ONE_SESSION = 100;
const waiting = new Map<string, number>();
/** Questions nobody has sent yet. One that is on its way may be from before the latest news. */
const unsent = new Map<string, Promise<Answer>>();

/** Asks in turn, and only once when several want to know the same. */
export function mayListen(
  config: Config,
  session: { access: string } | { session_id: string },
  org: string,
  project: string,
): Promise<Answer> {
  const key = JSON.stringify([config.coreUrl, session, org, project]);
  const same = unsent.get(key);
  if (same) return same;
  const full = open >= MOST_AT_ONCE;
  const whose = JSON.stringify(session);
  const theirs = waiting.get(whose) ?? 0;
  if (full && theirs >= MOST_OF_ONE_SESSION) return Promise.resolve({ ok: "unknown" });
  const answer = (async () => {
    if (full) {
      waiting.set(whose, theirs + 1);
      await new Promise<void>((go) => line.push(go));
      const left = (waiting.get(whose) ?? 1) - 1;
      if (left > 0) waiting.set(whose, left);
      else waiting.delete(whose);
    } else open += 1;
    unsent.delete(key);
    try {
      return await ask(config, session, org, project);
    } finally {
      // Whoever is next takes over this place
      const next = line.shift();
      if (next) next();
      else open -= 1;
    }
  })();
  if (full) unsent.set(key, answer);
  return answer;
}

/**
 * Ask Core whether a session may listen to a project, or to the person's own work. "unknown" means Core could not say.
 *
 * The cookie serves for the first question only. It runs out in 10 minutes while a screen stays
 * open, so after that the session it stood for is named instead.
 */
async function ask(
  config: Config,
  session: { access: string } | { session_id: string },
  org: string,
  project: string,
): Promise<Answer> {
  try {
    const r = await fetch(`${config.coreUrl}/internal/realtime/authorize`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-realtime-secret": config.coreSecret },
      body: JSON.stringify({
        ...session,
        org_id: org,
        project_id: project === MINE ? null : project,
      }),
      signal: AbortSignal.timeout(2_000),
    });
    if (r.status === 200) {
      const { seq, ...who } = (await r.json()) as { seq: number } & Who;
      return { ok: true, seq, who };
    }
    await r.body?.cancel();
    if (r.status === 401) return { ok: "signed out" };
    return r.status === 404 ? { ok: false } : { ok: "unknown" };
  } catch {
    return { ok: "unknown" };
  }
}
