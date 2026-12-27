/** Where an approval stands, in words for whoever reads them. */
import type { PortalRound, RoundView } from "@stratum/api-client";

export type Standing = "asked" | "approved" | "changes_requested" | "withdrawn";
export type Reader = "team" | "client";

export function sayStanding(standing: Standing | null, reader: Reader): string {
  switch (standing) {
    case "asked":
      return reader === "team" ? "Waiting for the client" : "Waiting for you";
    case "approved":
      return "Approved";
    case "changes_requested":
      return "Changes asked for";
    default:
      return "Taken back";
  }
}

/** One time it was asked, the same for the team and for the client. */
export interface Round {
  number: number;
  standing: Standing;
  version: number | null;
  /** What it was called and when it was due then. What was agreed is this, not what it is now. */
  title: string;
  due_on: string | null;
  note: string | null;
  wanted_by: string | null;
  asker: string;
  asked_at: string;
  decider: string | null;
  decided_at: string | null;
  reason: string | null;
}

export const teamRound = (r: RoundView): Round => ({
  number: r.number,
  standing: r.state,
  version: r.file_version,
  title: r.title,
  due_on: r.due_on,
  note: r.note,
  wanted_by: r.wanted_by,
  asker: r.asker,
  asked_at: r.asked_at,
  decider: r.decided_name,
  decided_at: r.decided_at,
  reason: r.reason,
});

export const clientRound = (r: PortalRound): Round => ({
  number: r.number,
  standing: r.decision ?? "asked",
  version: r.file_version,
  title: r.title,
  due_on: r.due_on,
  note: r.note,
  wanted_by: r.wanted_by,
  asker: r.asked_by,
  asked_at: r.asked_at,
  decider: r.decided_by,
  decided_at: r.decided_at,
  reason: r.reason,
});
