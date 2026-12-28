/** Task fields in words, for the history and for choosing between two versions. */
import type { CustomField, Dependency, Task } from "@stratum/api-client";
import { ownField } from "@stratum/shared/changed";
import { type Standing, sayStanding } from "@stratum/shared/client-words";
import { sayDuration } from "@stratum/shared/duration";
import { type Category, RichText, StatusMark } from "@stratum/ui";
import type { ReactNode } from "react";
import { sayValue } from "./custom-fields.tsx";
import { sayLink } from "./dependency-words.ts";
import { onDay } from "./projects.tsx";
import { type Rule, sayRule } from "./repeat-words.ts";

export const PRIORITY = ["Critical", "High", "Normal", "Low"] as const;

export const FIELDS: Record<string, string> = {
  title: "Title",
  description: "Description",
  status_id: "Status",
  priority: "Priority",
  owner_id: "Owner",
  contributor_ids: "Contributors",
  label_ids: "Labels",
  start_on: "Start",
  due_on: "Due",
  estimate_secs: "Estimate",
  parent_id: "Part of",
  project_id: "Moved",
  milestone: "Milestone",
  waits_for: "Waits for",
  holds_back: "Holds back",
  repeats: "Repeats",
  client_visible: "The client sees it",
  client_note: "Note to the client",
  waits_for_client: "The client’s turn",
  needs_approval: "Needs the client’s approval",
  approval: "Approval",
};

export interface Names {
  code: string;
  statuses: { id: string; name: string; category: Category }[];
  labels: { id: string; name: string }[];
  fields: CustomField[];
  tasks: Task[];
  nameOf: (id: string) => string;
  realNameOf?: (id: string) => string;
}

interface Link {
  number: number;
  title: string;
  kind: Dependency["kind"];
  lag: number;
}

const by = <T extends { id: string }>(list: T[], value: unknown): T | undefined =>
  // History keeps names with the ids, because either can be gone by now
  typeof value === "string" ? list.find((x) => x.id === value) : (value as T);

/** `custom.` and an id stands for one of the project's own fields. */
export const nameOfField = (field: string, names: Names): string => {
  const id = ownField(field);
  return (id ? names.fields.find((f) => f.id === id)?.name : FIELDS[field]) ?? field;
};

export function inWords(field: string, value: unknown, names: Names): ReactNode {
  const own = names.fields.find((f) => f.id === ownField(field));
  if (own) return sayValue(own, value, names.nameOf);
  // From a project that this person cannot open
  if (field === "project_id" && !value) return "another project";
  if (value === null || value === undefined || (Array.isArray(value) && value.length === 0))
    return "nothing";
  switch (field) {
    case "milestone":
    case "client_visible":
    case "waits_for_client":
    case "needs_approval":
      return value ? "yes" : "no";
    case "approval":
      return sayStanding(value as Standing, "team");
    case "waits_for":
    case "holds_back": {
      const link = value as Link;
      return `${names.code}-${link.number} ${link.title}: ${sayLink(field, link.kind, link.lag)}`;
    }
    case "repeats":
      return sayRule(value as Rule);
    case "description":
      return <RichText doc={value as Record<string, unknown>} />;
    case "status_id": {
      const status = by(names.statuses, value);
      return status ? <StatusMark category={status.category} name={status.name} /> : "a status";
    }
    case "priority":
      return PRIORITY[value as number];
    case "owner_id":
      return names.nameOf(value as string);
    case "contributor_ids":
      return (value as string[]).map(names.nameOf).join(", ");
    case "label_ids":
      return (value as unknown[]).map((v) => by(names.labels, v)?.name ?? "a label").join(", ");
    case "start_on":
    case "due_on":
      return onDay(value as string);
    case "estimate_secs":
      return sayDuration(value as number);
    case "parent_id": {
      const parent = by(names.tasks, value);
      return parent ? `${names.code}-${parent.number} ${parent.title}` : "another task";
    }
    case "project_id": {
      const was = value as { code: string; number: number };
      return `${was.code}-${was.number}`;
    }
    default:
      return String(value);
  }
}
