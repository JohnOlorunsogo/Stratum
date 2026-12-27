/** What travels between a screen and Realtime. Shared with the web app by type import. */

/** In place of a project: whatever changes the person's own work, in any project. Such changes have
 * no common count, so `seq` says nothing there. */
export const MINE = "mine";

export type ClientMessage =
  { op: "listen"; org: string; project: string } | { op: "stop"; org: string; project: string };

/** Says what changed, never the content. The screen fetches that with its own permissions. */
export interface Change {
  seq: number;
  type: string;
  subject: string;
  actor: string | null;
  version: number;
  changed: string[];
  traceparent: string | null;
}

export type ServerMessage =
  /** `seq` is the project's latest event number: load data after this, then count from here. */
  | { op: "listening"; project: string; seq: number }
  | ({ op: "change"; project: string } & Change)
  /** No access, or access has ended. */
  | { op: "refused"; project: string }
  /** Something may have been missed: load again. */
  | { op: "reload" }
  /** Nothing new. A browser cannot see pings, and must know when a connection died in silence. */
  | { op: "beat" };

/** Closing code: the session ended or needs a new token. Refresh it, then connect again. */
export const SIGNED_OUT = 4401;

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

export function parseClientMessage(raw: string): ClientMessage | null {
  try {
    const m: unknown = JSON.parse(raw);
    if (typeof m !== "object" || m === null) return null;
    const { op, org, project } = m as Record<string, unknown>;
    if (op !== "listen" && op !== "stop") return null;
    if (typeof org !== "string" || typeof project !== "string") return null;
    return UUID.test(org) && (project === MINE || UUID.test(project)) ? { op, org, project } : null;
  } catch {
    return null;
  }
}
