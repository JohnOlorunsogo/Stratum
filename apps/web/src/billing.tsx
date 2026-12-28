/** What clients can be billed for, and what was handed over for billing before. */
import { data, type ExportView, newKey, type ToBill } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Button, Check, DateInput } from "@stratum/ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api } from "./data.ts";
import { download } from "./download.ts";
import { sayMoney } from "./numbers.ts";
import { Page, Problem, Section, Sure, when } from "./parts.tsx";
import { Loading } from "./project.tsx";
import { onDay } from "./projects.tsx";
import { exportsQuery, reloadTime, toBillQuery } from "./time.ts";
import { sayTime } from "./time-lines.tsx";

export function Billing({ org }: { org: string }) {
  return (
    <Page title="Billing">
      <ToBeBilled org={org} />
      <Before org={org} />
    </Page>
  );
}

/** Approved, with a rate, and not handed over before. */
const ready = (p: ToBill) =>
  p.unpriced_seconds === 0 && (p.seconds !== 0 || p.time_minor !== 0 || p.expense_minor !== 0);
const worth = (p: ToBill) => p.time_minor + p.expense_minor;

function ToBeBilled({ org }: { org: string }) {
  const [through, setThrough] = useState<string | null>(today());
  const { data: items, error } = useQuery({
    ...toBillQuery(org, through ?? ""),
    enabled: through !== null,
  });
  // Everything that is ready, unless someone unticks it
  const [without, setWithout] = useState(new Set<string>());
  const [made, setMade] = useState(false);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  if (error && !items) throw error;
  const chosen = (items ?? []).filter((p) => ready(p) && !without.has(p.project.id));
  const sums = Map.groupBy(chosen, (p) => p.currency);
  const make = () =>
    void run(async () => {
      if (!through) return;
      const body = { project_ids: chosen.map((p) => p.project.id).sort(), through_on: through };
      // The same projects can be exported again tomorrow, so what is in them counts too
      const what = JSON.stringify([body, chosen]);
      if (attempt.current.what !== what) attempt.current = { what, key: newKey() };
      await api.POST("/v1/orgs/{org_id}/exports/billing", {
        params: { path: { org_id: org }, header: { "idempotency-key": attempt.current.key } },
        body,
      });
      setMade(true);
      await reloadTime(org);
    });
  return (
    <Section
      title="To bill"
      about="Approved, billable time and expenses that were not exported before, on projects you lead or manage."
    >
      <DateInput
        label="Up to and including"
        help="Everything older that was never exported is included too"
        value={through}
        onChange={(d) => {
          setMade(false);
          setThrough(d);
        }}
      />
      {!items && through && <Loading what="what can be billed" />}
      {items?.length === 0 && <p>Nothing is left to bill.</p>}
      {items && items.length > 0 && (
        <ul className="lines" aria-label="Projects to bill">
          {items.map((p) => (
            <li key={p.project.id}>
              <div>
                <Check
                  isSelected={ready(p) && !without.has(p.project.id)}
                  isDisabled={!ready(p)}
                  onChange={(on) => {
                    const next = new Set(without);
                    if (on) next.delete(p.project.id);
                    else next.add(p.project.id);
                    setWithout(next);
                  }}
                >
                  <span className="line-title">{p.project.name}</span>
                  {p.client && `, ${p.client}`}
                </Check>
                <p className="quiet">
                  {sayTime(p.seconds)}
                  {p.kind === "fixed_price" && ", at a fixed price"}
                  {p.expense_minor > 0 &&
                    p.currency &&
                    `, expenses ${sayMoney(p.expense_minor, p.currency)}`}
                  {p.unapproved_seconds !== 0 &&
                    `. ${sayTime(p.unapproved_seconds)} not approved yet`}
                </p>
                {p.unpriced_seconds !== 0 && (
                  <p className="quiet">
                    {sayTime(p.unpriced_seconds)} has no rate. Add one before you export this
                    project.
                  </p>
                )}
              </div>
              {p.currency && (
                <span className="code billing-amount">{sayMoney(worth(p), p.currency)}</span>
              )}
            </li>
          ))}
        </ul>
      )}
      {chosen.length > 0 && (
        <p>
          <strong>
            {[...sums]
              .map(([currency, some]) =>
                currency
                  ? sayMoney(
                      some.reduce((n, p) => n + worth(p), 0),
                      currency,
                    )
                  : "",
              )
              .filter(Boolean)
              .join(" and ")}
          </strong>{" "}
          for {chosen.length} {chosen.length === 1 ? "project" : "projects"}. Exporting marks it as
          billed, so it is never billed twice.
        </p>
      )}
      <Problem>{problem}</Problem>
      <p role="status">{made && "Exported. Download it below."}</p>
      <Button
        kind="primary"
        tip="Makes a file that you download below. Nothing is sent to the client"
        isDisabled={busy || chosen.length === 0}
        onPress={make}
      >
        Export for billing
      </Button>
    </Section>
  );
}

function Before({ org }: { org: string }) {
  const list = useInfiniteQuery(exportsQuery(org));
  const [going, setGoing] = useState<ExportView | null>(null);
  const { busy, problem, run } = useAction();
  if (list.error && !list.data) throw list.error;
  const all = list.data?.pages.flatMap((p) => p.items) ?? [];
  const get = (e: ExportView, detail: boolean) =>
    void run(async () =>
      download(
        await data(
          api.GET("/v1/orgs/{org_id}/exports/billing/{export_id}/csv", {
            params: { path: { org_id: org, export_id: e.id }, query: { detail } },
            parseAs: "blob",
          }),
        ),
        `billing-${e.through_on}${detail ? "-detail" : ""}.csv`,
      ),
    );
  return (
    <Section title="Exports" about="Each can be downloaded again. It stays as it was made.">
      {list.data && all.length === 0 && <p>None yet.</p>}
      <Problem>{problem}</Problem>
      {all.length > 0 && (
        <ul className="lines lines-tools" aria-label="Billing exports">
          {all.map((e) => {
            const name = `the export of ${e.through_on}`;
            return (
              <li key={e.id}>
                <div>
                  <p className="line-title billing-amount-title">
                    {e.totals.map((t) => sayMoney(t.amount_minor, t.currency)).join(" and ")}
                  </p>
                  <p className="quiet">
                    Up to {onDay(e.through_on)}. {e.projects.map((p) => p.name).join(", ")}
                  </p>
                  <p className="quiet">
                    {e.person}, {when(e.created_at)}
                    {e.cancelled_at && ". Cancelled"}
                  </p>
                </div>
                <div className="row">
                  <Button
                    kind="quiet"
                    isDisabled={busy}
                    aria-label={`Download ${name}`}
                    tip="A CSV file with one line for each project and rate"
                    onPress={() => get(e, false)}
                  >
                    Download
                  </Button>
                  <Button
                    kind="quiet"
                    isDisabled={busy}
                    aria-label={`Download every entry of ${name}`}
                    tip="A CSV file with each entry and expense, who it was and the note"
                    onPress={() => get(e, true)}
                  >
                    Every entry
                  </Button>
                  {!e.cancelled_at && (
                    <Button
                      kind="quiet"
                      aria-label={`Cancel ${name}`}
                      tip="Puts all that is in it back under To bill. The export stays in this list"
                      onPress={() => setGoing(e)}
                    >
                      Cancel
                    </Button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
      <Sure
        title="Cancel this export?"
        button="Cancel export"
        isOpen={going !== null}
        onClose={() => setGoing(null)}
        onSure={async () => {
          await api.POST("/v1/orgs/{org_id}/exports/billing/{export_id}/cancel", {
            params: { path: { org_id: org, export_id: going?.id ?? "" } },
          });
          await reloadTime(org);
        }}
      >
        <p>
          All that is in it can be billed again. Do this only if no invoice was sent from this
          export.
        </p>
      </Sure>
    </Section>
  );
}
