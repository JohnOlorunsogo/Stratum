/** Weeks that wait for someone who leads or manages the project. */
import { data, ifMatch, type SheetView } from "@stratum/api-client";
import { day } from "@stratum/shared/day";
import { LONGEST_NOTE } from "@stratum/shared/limits";
import { plusDays } from "@stratum/shared/weeks";
import { Button, Dialog, Field } from "@stratum/ui";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "./action.ts";
import { api, meQuery } from "./data.ts";
import { Empty, Page, Problem } from "./parts.tsx";
import { PersonFace } from "./person-face.tsx";
import { Loading } from "./project.tsx";
import { reloadTime, sheetQuery, waitingSheetsQuery } from "./time.ts";
import { sayTime, TimeLines } from "./time-lines.tsx";

const span = (week: string) =>
  `${day.format(new Date(week))} to ${day.format(new Date(plusDays(week, 6)))}`;

export function Approvals({ org }: { org: string }) {
  const { data: sheets, error } = useQuery(waitingSheetsQuery(org));
  const [open, setOpen] = useState<SheetView | null>(null);
  const [said, setSaid] = useState("");
  if (error && !sheets) throw error;
  return (
    <Page title="Approvals">
      <p className="visually-hidden" role="status">
        {said}
      </p>
      {!sheets && <Loading what="what waits for you" />}
      {sheets?.length === 0 && (
        <Empty scene="approvals-none" title="Nothing waits for you">
          <p>Weeks people submit on projects you lead or manage appear here.</p>
        </Empty>
      )}
      {sheets && sheets.length > 0 && (
        <div className="lines-pane">
          <ul className="approval-cards" aria-label="Weeks to approve">
            {sheets.map((s) => (
              <li key={s.id} className="approval-card">
                <div className="member-lead">
                  <PersonFace id={s.user_id} name={s.person} />
                  <div>
                    <p className="line-title">
                      {s.person}, {s.project?.name}
                    </p>
                    <p className="quiet">
                      {span(s.week_on)}. {sayTime(s.seconds)}, {sayTime(s.billable_seconds)}{" "}
                      billable
                      {!s.may_decide && ". Someone else has to approve your own"}
                    </p>
                  </div>
                </div>
                <Button
                  kind={s.may_decide ? "primary" : "plain"}
                  aria-label={`Review ${s.person}, ${s.project?.name}, ${span(s.week_on)}`}
                  tip="Shows every entry of that week. Nothing is decided by opening it"
                  onPress={() => setOpen(s)}
                >
                  Review
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <Dialog
        title={open ? `${open.person}, ${span(open.week_on)}` : ""}
        isOpen={open !== null}
        onClose={() => setOpen(null)}
      >
        {open && (
          <Decide
            org={org}
            sheet={open}
            onDone={(how) => {
              setSaid(`${open.person}: ${how}`);
              setOpen(null);
            }}
          />
        )}
      </Dialog>
    </Page>
  );
}

interface DecideProps {
  org: string;
  sheet: SheetView;
  onDone: (how: string) => void;
}

function Decide({ org, sheet, onDone }: DecideProps) {
  const { data: me } = useSuspenseQuery(meQuery);
  // What is approved is what is read here: its version goes along
  const { data: found, error } = useQuery(sheetQuery(org, sheet.id));
  const [returning, setReturning] = useState(false);
  const [reason, setReason] = useState("");
  const { busy, problem, run } = useAction();
  if (error) return <Problem>This week is no longer waiting.</Problem>;
  if (!found) return <p role="status">Loading the week</p>;
  const params = {
    path: { org_id: org, sheet_id: sheet.id },
    header: { "if-match": ifMatch(found.version) },
  };
  const decide = (how: string, act: () => Promise<unknown>) =>
    void run(async () => {
      try {
        await act();
      } finally {
        await reloadTime(org);
      }
      onDone(how);
    });
  return (
    <div className="stack">
      <p>
        {found.project?.name}: {sayTime(found.seconds)}, {sayTime(found.billable_seconds)} billable.
      </p>
      <TimeLines
        org={org}
        me={me.user.id}
        entries={found.entries}
        label="Time in this week"
        dated={(d) => day.format(new Date(d))}
      />
      {returning && (
        <Field
          label="What should change"
          help="They read this above their week when it comes back"
          value={reason}
          onChange={setReason}
          maxLength={LONGEST_NOTE}
          isRequired
          autoFocus
        />
      )}
      <Problem>{problem}</Problem>
      {found.state !== "submitted" ? (
        <p>This week was withdrawn or decided meanwhile.</p>
      ) : (
        found.may_decide && (
          <div className="row">
            {!returning && (
              <Button
                kind="primary"
                isDisabled={busy}
                tip="Locks the time at the rate it has now. Later changes are made as corrections"
                onPress={() =>
                  decide("approved", () =>
                    data(api.POST("/v1/orgs/{org_id}/timesheets/{sheet_id}/approve", { params })),
                  )
                }
              >
                Approve
              </Button>
            )}
            <Button
              kind={returning ? "primary" : "plain"}
              isDisabled={busy || (returning && !reason.trim())}
              tip={
                returning
                  ? "Opens the week again for them, with what you wrote"
                  : "You say what should change, and they can submit again"
              }
              onPress={() =>
                returning
                  ? decide("returned", () =>
                      data(
                        api.POST("/v1/orgs/{org_id}/timesheets/{sheet_id}/return", {
                          params,
                          body: { reason: reason.trim() },
                        }),
                      ),
                    )
                  : setReturning(true)
              }
            >
              Return
            </Button>
            {returning && (
              <Button kind="quiet" onPress={() => setReturning(false)}>
                Cancel
              </Button>
            )}
          </div>
        )
      )}
    </div>
  );
}
