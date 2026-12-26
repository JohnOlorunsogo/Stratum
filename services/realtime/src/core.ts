import type { Config } from "./config.ts";

export type Answer = { ok: true; seq: number } | { ok: false } | { ok: "unknown" };

/** Ask Core whether a session may listen to a project. "unknown" means Core could not say. */
export async function mayListen(
  config: Config,
  session: string,
  org: string,
  project: string,
): Promise<Answer> {
  try {
    const r = await fetch(`${config.coreUrl}/internal/realtime/authorize`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-realtime-secret": config.coreSecret },
      body: JSON.stringify({ session, org_id: org, project_id: project }),
      signal: AbortSignal.timeout(2_000),
    });
    if (r.status === 200) return { ok: true, seq: ((await r.json()) as { seq: number }).seq };
    await r.body?.cancel();
    return r.status === 404 ? { ok: false } : { ok: "unknown" };
  } catch {
    return { ok: "unknown" };
  }
}
