/** What a notice says. The parts go around the link to what it is about. */
import type { NoticeView } from "@stratum/api-client";
import { day } from "./day.ts";

export type NoticeKind = NoticeView["kind"];

/** In the order the settings list them. */
export const NOTICE_KINDS: { id: NoticeKind; text: string }[] = [
  { id: "assigned", text: "Someone gives you a task" },
  { id: "mentioned", text: "Someone mentions you" },
  { id: "commented", text: "Someone comments on your work, or in a thread you are in" },
  { id: "approval", text: "Time is sent for your approval, or yours is decided on" },
  { id: "client", text: "The client answers, or it is the client’s turn" },
  { id: "due", text: "Your task is due, late, or its due date moves" },
  { id: "status", text: "The status of your task changes" },
  { id: "budget", text: "A budget you look after reaches a warning level" },
];

/** Clients hear of less, so they choose about less. */
export const CLIENT_KINDS: typeof NOTICE_KINDS = [
  { id: "client", text: "Something waits for you, or for your approval" },
  { id: "commented", text: "The team writes to you" },
  { id: "mentioned", text: "Someone mentions you" },
];

const date = (d: string) => day.format(new Date(d));

/** "Ada", "Ada and Ben", "Ada and 2 others" */
export function sayWho(actors: string[]): string {
  const [first = "Someone", second, ...more] = actors;
  if (!second) return first;
  return more.length === 0 ? `${first} and ${second}` : `${first} and ${more.length + 1} others`;
}

export interface Said {
  /** Null when nobody did it. */
  who: string | null;
  before: string;
  /** In place of the one thing it is about. */
  many: string | null;
  after: string;
}

export function sayNotice(
  n: Pick<NoticeView, "kind" | "what" | "count" | "actors" | "subjects" | "project">,
): Said {
  const [first] = n.subjects;
  const one = n.count === 1;
  const who = sayWho(n.actors);
  const many = one ? null : `${n.count} tasks`;
  switch (n.kind) {
    case "assigned":
      return { who, before: "gave you", many, after: "" };
    case "mentioned":
      return { who, before: "mentioned you on", many: null, after: "" };
    case "commented":
      return { who, before: "commented on", many: null, after: "" };
    case "status":
      return {
        who,
        before: "changed the status of",
        many,
        after: one && first?.status ? `to ${first.status}` : "",
      };
    case "due":
      if (n.what === "moved") {
        const to = first?.due_on ? `to ${date(first.due_on)}` : "";
        return { who, before: "changed the due date of", many, after: one ? to : "" };
      }
      return {
        who: null,
        before: n.what === "late" ? "Late:" : "Due soon:",
        many,
        after: one && first?.due_on ? `(${date(first.due_on)})` : "",
      };
    case "approval": {
      const before =
        n.what === "submitted" ? "sent time for your approval:" : `${n.what} your time:`;
      return { who, before, many: one ? null : `${n.count} timesheets`, after: "" };
    }
    case "client": {
      const things = `${n.count} things`;
      const said: Record<string, [string, string]> = {
        asked: ["asks for your approval of", ""],
        waiting: ["is waiting for you:", ""],
        approved: ["approved", ""],
        changes_requested: ["asked for changes to", ""],
      };
      const [before, after] = said[n.what] ?? ["changed", ""];
      return { who, before, many: one ? null : things, after };
    }
    case "budget":
      return {
        who: null,
        before: "The budget of",
        many: null,
        after: `has reached ${n.what}%`,
      };
  }
}
