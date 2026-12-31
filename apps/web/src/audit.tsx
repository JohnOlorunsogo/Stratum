/** Who did what in the organization. Records cannot be changed, only added. */
import { type AuditRecord, data } from "@stratum/api-client";
import { Button, DateInput, Pick } from "@stratum/ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "./action.ts";
import { api, membersQuery } from "./data.ts";
import { download } from "./download.ts";
import { Empty, Page, Problem, when } from "./parts.tsx";

const ACTIONS: Record<string, string> = {
  "session.started": "Signed in",
  "session.ended": "Session ended",
  "session.failed": "Sign-in failed",
  "method.added": "Way to sign in added",
  "method.removed": "Way to sign in removed",
  "recovery_codes.created": "New recovery codes made",
  "account.reset_started": "Sign-in reset started",
  "account.reset": "Sign-in reset",
  "organization.created": "Organization created",
  "organization.approved": "Organization approved",
  "organization.refused": "Organization refused",
  "organization.suspended": "Organization closed for now",
  "organization.reopened": "Organization opened again",
  "organization.restored": "Work of the organization put back to an earlier moment",
  "organization.closing": "Organization closed by an owner, to be deleted",
  "organization.kept": "Closing of the organization taken back",
  "support.allowed": "Support allowed to look",
  "support.ended": "Support no longer allowed to look",
  "support.looked": "Support looked",
  "organization.changed": "Organization settings changed",
  "plan.changed": "Plan changed",
  "ownership.transferred": "Ownership handed over",
  "member.added": "Member added",
  "member.changed": "Member’s role changed",
  "member.removed": "Member removed",
  "member.unlocked": "Member let back in",
  "invitation.sent": "Invitation sent",
  "invitation.withdrawn": "Invitation withdrawn",
  "domain.added": "Domain added",
  "domain.verified": "Domain proven",
  "domain.failed": "Domain record missing",
  "domain.changed": "Domain joining changed",
  "domain.removed": "Domain removed",
  "join.requested": "Asked to join",
  "join.approved": "Request to join approved",
  "join.refused": "Request to join refused",
  "project.members_changed": "Project members changed",
  "project.access_taken": "Administrator took access to a project",
  "project.visibility_changed": "Who can see a project changed",
  "project.archived": "Project archived",
  "project.unarchived": "Project taken out of the archive",
  "project.deleted": "Project deleted",
  "project.restored": "Project restored",
  "project.exported": "Project exported",
  "task.trashed": "Task deleted",
  "task.restored": "Task restored",
  "client.created": "Client added",
  "client.changed": "Client changed",
  "client.removed": "Client removed",
  "calendar.created": "Calendar added",
  "calendar.changed": "Calendar changed",
  "calendar.removed": "Calendar removed",
  "template.created": "Template saved",
  "template.version_saved": "New version of a template saved",
  "template.changed": "Template renamed",
  "template.removed": "Template removed",
  "team.created": "Team created",
  "team.changed": "Team changed",
  "team.removed": "Team removed",
  "time.corrected": "Time of someone else corrected",
  "timesheet.approved": "Week approved",
  "timesheet.returned": "Week returned",
  "job_role.created": "Job role added",
  "job_role.renamed": "Job role renamed",
  "job_role.removed": "Job role removed",
  "job_role.changed": "Job roles of a person changed",
  "rate_card.changed": "Rates changed",
  "rate_card.removed": "Rates removed",
  "budget.changed": "Budget changed",
  "expense.changed": "Expense of someone else changed",
  "expense.approved": "Expense approved",
  "expense.reopened": "Approval of an expense taken back",
  "file.blocked": "File blocked by the virus check",
  "file.deleted": "File deleted",
  "item.shared": "Shared with the client",
  "item.unshared": "No longer shared with the client",
  "approval.requested": "Client asked for approval",
  "approval.withdrawn": "Question to the client taken back",
  "approval.decided": "Client decided",
  "billing.exported": "Billing exported",
  "billing.cancelled": "Billing export cancelled",
  "comment.removed": "Comment of someone else deleted",
  "dashboard.changed": "What administrators see changed",
  "ai.switched_on": "AI switched on",
  "ai.switched_off": "AI switched off",
  "ai.connected": "AI model connected",
  "ai.disconnected": "AI model removed",
  "ai.model_chosen": "AI model chosen",
  "ai.limit_changed": "Monthly limit for AI changed",
  "ai.records_deleted": "AI records deleted",
  "audit.exported": "Audit log exported",
  "api_key.created": "API key made",
  "export.asked": "Export of everything asked for",
  "export.opened": "Export of everything downloaded",
  "export.removed": "Export of everything removed",
  "sso.saved": "Single sign-on set up",
  "sso.tested": "Single sign-on tried",
  "sso.changed": "Single sign-on changed",
  "sso.removed": "Single sign-on removed",
  "sso.passed": "Came in through single sign-on",
  "api_key.ended": "API key ended",
};

const WORDS: Record<string, string> = {
  allows: "it can",
  sso: "single sign-on",
  adds_people: "adds new people",
  write: "read and change",
  totp: "authenticator app",
  recovery_code: "recovery code",
  // What administrators see on their dashboard
  true: "on",
  false: "off",
  presence: "who is here",
  sign_in: "how people sign in",
  weeks: "tasks finished and added",
  waiting: "waiting for clients",
  hours: "hours by team",
  to_bill: "ready to bill",
  google: "Google",
  microsoft: "Microsoft",
  began_to_pay: "opened the payment page",
  opened_invoices: "opened invoices and card",
  ended_by_user: "ended by the person",
  extras: "also allowed",
  extras_before: "also allowed before",
  person: "about",
  role_before: "role before",
  handed_to: "open tasks went to",
};
/** Details that hold the ids of people. */
const PEOPLE = new Set(["person", "added", "removed", "handed_to"]);
const say = (word: string) => WORDS[word] ?? word.replaceAll("_", " ");

/** "method: password+totp" as "method: password and authenticator app". Ids become names. */
function detailOf(r: AuditRecord, nameOf: (id: string) => string): string {
  return (
    Object.entries(r.detail)
      // An id of a project says nothing here. The exported file has it
      .filter(([key, value]) => value && key !== "how" && key !== "project" && value !== "support")
      .map(([key, value]) => {
        if (PEOPLE.has(key)) return `${say(key)}: ${value.split(",").map(nameOf).join(", ")}`;
        const parts = value.split(key === "method" ? "+" : ",").map(say);
        return `${say(key)}: ${parts.join(" and ")}`;
      })
      .join(" · ")
  );
}

/** A date the person picked, as the moment that day begins where they are. */
const startOf = (day: string, plus = 0) => {
  const [y, m, d] = day.split("-").map(Number) as [number, number, number];
  return new Date(y, m - 1, d + plus).toISOString();
};

export function AuditLog({ org }: { org: string }) {
  const { data: members = [] } = useQuery(membersQuery(org));
  const [actor, setActor] = useState("all");
  const [action, setAction] = useState("all");
  const [since, setSince] = useState<string | null>(null);
  const [until, setUntil] = useState<string | null>(null);
  const { busy, problem, run } = useAction();
  const filter = {
    ...(actor === "all" ? {} : { actor }),
    ...(action === "all" ? {} : { action }),
    ...(since ? { since: startOf(since) } : {}),
    ...(until ? { until: startOf(until, 1) } : {}),
  };
  const log = useInfiniteQuery({
    queryKey: ["audit", org, filter],
    queryFn: ({ pageParam: cursor }) =>
      data(
        api.GET("/v1/orgs/{org_id}/audit-events", {
          params: { path: { org_id: org }, query: { ...filter, ...(cursor ? { cursor } : {}) } },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    staleTime: 0,
  });
  if (log.error && !log.data) throw log.error;
  const nameOf = (id: string) => members.find((m) => m.user_id === id)?.name ?? "someone who left";
  const records = log.data?.pages.flatMap((p) => p.items);

  const save = async () => {
    const file = await data(
      api.POST("/v1/orgs/{org_id}/audit-events/export", {
        params: { path: { org_id: org } },
        body: filter,
        parseAs: "blob",
      }),
    );
    download(file, "audit-log.csv");
  };

  return (
    <Page title="Audit log">
      <div className="filters">
        <Pick
          label="Person"
          value={actor}
          choices={[
            { id: "all", text: "Everyone" },
            ...members.map((m) => ({ id: m.user_id, text: m.name })),
          ]}
          onChange={setActor}
        />
        <Pick
          label="Action"
          value={action}
          choices={[
            { id: "all", text: "Everything" },
            ...Object.entries(ACTIONS).map(([id, text]) => ({ id, text })),
          ]}
          onChange={setAction}
        />
        <DateInput label="From" value={since} onChange={setSince} />
        <DateInput label="To" value={until} onChange={setUntil} />
        <Button
          isDisabled={busy}
          tip="What the filters show, up to the newest 50,000. The export is recorded too"
          onPress={() => void run(save)}
        >
          Export CSV
        </Button>
      </div>
      <Problem>{problem}</Problem>
      {!records && <p role="status">Loading the log</p>}
      {records?.length === 0 && (
        <Empty scene="nothing-found" title="Nothing found">
          <p>No record matches these filters.</p>
        </Empty>
      )}
      {records && records.length > 0 && (
        <table className="list audit-list" aria-label="Audit log">
          <thead>
            <tr>
              <th scope="col" className="col-when">
                When
              </th>
              <th scope="col">What</th>
              <th scope="col">Who</th>
              <th scope="col" className="col-from">
                From
              </th>
            </tr>
          </thead>
          <tbody>
            {records.map((r) => (
              <Line key={r.seq} record={r} nameOf={nameOf} />
            ))}
          </tbody>
        </table>
      )}
      {log.hasNextPage && (
        <Button isDisabled={log.isFetchingNextPage} onPress={() => void log.fetchNextPage()}>
          Show older
        </Button>
      )}
    </Page>
  );
}

/** What only our own people do. */
const OURS = new Set([
  "organization.approved",
  "organization.refused",
  "organization.suspended",
  "organization.reopened",
  "support.looked",
]);

function who(r: AuditRecord): string {
  if (r.actor_name) return r.actor_name;
  if (r.actor_id) return "Someone who left";
  return OURS.has(r.action) || r.detail.by === "support" ? "Stratum support" : "Nobody signed in";
}

function Line({ record: r, nameOf }: { record: AuditRecord; nameOf: (id: string) => string }) {
  const about = r.target_kind === "user" && r.target_id !== r.actor_id && r.target_name;
  const detail = detailOf(r, nameOf);
  return (
    <tr>
      <td className="col-when code">{when(r.at)}</td>
      <td>
        <span className="title">{ACTIONS[r.action] ?? r.action}</span>
        {about && `: ${about}`}
        {detail && <span className="quiet under">{detail}</span>}
      </td>
      <td>{who(r)}</td>
      <td className="col-from">
        {r.device ?? "Stratum"}
        {r.ip && <span className="quiet under code">{r.ip}</span>}
      </td>
    </tr>
  );
}
