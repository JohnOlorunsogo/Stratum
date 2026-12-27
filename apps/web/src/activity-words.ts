/** What happened in a project, in words. */
import type { HappeningView } from "@stratum/api-client";
import { ownField } from "@stratum/shared/changed";

export const TOPICS = [
  { id: "all", text: "Everything" },
  { id: "tasks", text: "Tasks" },
  { id: "comments", text: "Comments" },
  { id: "files", text: "Files" },
  { id: "approvals", text: "Approvals" },
  { id: "plan", text: "Plan" },
  { id: "project", text: "Project" },
] as const;
export type TopicChoice = (typeof TOPICS)[number]["id"];

const FIELDS: Record<string, string> = {
  status_id: "the status",
  title: "the title",
  description: "the description",
  priority: "the priority",
  owner_id: "the owner",
  contributor_ids: "the contributors",
  label_ids: "the labels",
  start_on: "the start",
  due_on: "the due date",
  estimate_secs: "the estimate",
  parent_id: "where it belongs",
  milestone: "whether it is a milestone",
  repeat_id: "how it repeats",
  client_visible: "whether the client sees",
  client_note: "the note to the client",
  waits_for_client: "whose turn it is",
  needs_approval: "whether the client must approve",
  approval: "the approval",
  custom: "a field",
  // Of a project
  name: "the name",
  code: "the code",
  client_id: "the client",
  lead_id: "the lead",
  status: "the status",
  visibility: "who can open it",
  calendar_id: "the calendar",
  labels: "the labels",
  statuses: "the statuses",
  fields: "the fields",
  health: "how it is going",
  archived: "whether it is archived",
  deleted: "whether it is deleted",
};

const join = (words: string[]) =>
  words.length < 2 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

/** What someone did, up to the name of the task, which follows as a link. */
export function sayDone(h: Pick<HappeningView, "kind" | "changed" | "about">): string {
  const what = join([
    ...new Set(h.changed.map((c) => (ownField(c) ? "a field" : (FIELDS[c] ?? "something")))),
  ]);
  switch (h.kind) {
    case "work.task.created":
      return "added";
    case "work.task.changed":
      return `changed ${what} of`;
    case "work.task.moved":
      return "moved to another project";
    case "work.task.trashed":
      return "deleted";
    case "work.task.restored":
      return "restored";
    case "work.plan.changed":
      return "changed the plan";
    case "work.project.created":
      return "started the project";
    case "work.project.members_changed":
      return "changed who is on the project";
    case "work.project.changed":
      return `changed ${what}`;
    case "collab.comment.added":
      return h.about === "project" ? "commented on the project" : "commented on";
    case "collab.approval.requested":
      return "asked the client to approve";
    case "collab.approval.decided":
      return h.changed.includes("approved") ? "approved" : "answered the question about";
    case "collab.approval.withdrawn":
      return "took back the question about";
    case "file.version.ready":
      return "added a file:";
    case "file.version.blocked":
      return "tried to add a file that was blocked:";
    case "file.file.deleted":
      return "deleted a file";
    default:
      return "changed something";
  }
}
