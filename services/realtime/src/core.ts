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

/**
 * Ask Core whether a session may listen to a project, or to the person's own work. "unknown" means Core could not say.
 *
 * The cookie serves for the first question only. It runs out in 10 minutes while a screen stays
 * open, so after that the session it stood for is named instead.
 */
export async function mayListen(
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
