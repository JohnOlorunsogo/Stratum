import type { Done } from "@stratum/api-client/console";
import type { Status } from "./data.ts";

export const STATUS: Record<Status, string> = {
  held: "Waits for a decision",
  active: "Open",
  suspended: "Suspended",
  closing: "Closed by an owner",
  closed: "Refused",
};
export const PLANS: Record<string, string> = {
  trial: "Trial",
  team: "Team",
  business: "Business",
  enterprise: "Enterprise",
};

/** Said in words. The color only helps to find it. */
export function StatusWord({ status }: { status: Status }) {
  return (
    <span className="status" data-status={status}>
      {STATUS[status]}
    </span>
  );
}

const DID: Record<string, string> = {
  "operator.invited": "Operator invited",
  "operator.enrolled": "Set up a key",
  "operator.ended": "Operator ended",
  "operator.signed_in": "Signed in",
  "operator.signed_out": "Signed out",
  "organizations.searched": "Searched organizations",
  "organization.opened": "Opened its page",
  "organization.approve": "Approved it",
  "organization.refuse": "Refused it",
  "organization.suspend": "Suspended it",
  "organization.reopen": "Opened it again",
  "organization.limits": "Changed plan or limits",
  "owner.reset": "Sent an owner a way back in",
  "owner.unlock": "Let an owner back in",
  "content.ask": "Asked to look at content",
  "content.look": "Looked at content",
  "ai.stop": "Stopped AI for everyone",
  "ai.open": "Opened AI to everyone",
  "ai.let_in": "Let it use AI",
  "ai.take_out": "Took AI away from it",
};
export function did(line: Done): string {
  const base = line.action.replace(/\.refused$/, "");
  const words = DID[base] ?? line.action;
  return base === line.action ? words : `${words}: refused by the system`;
}

const GB = 1e9;
export function size(bytes: number): string {
  return bytes < GB / 100 ? `${(bytes / 1e6).toFixed(1)} MB` : `${(bytes / GB).toFixed(2)} GB`;
}
