/** The money of one project: how much is used, at which rates, and what was spent. */
import {
  type BudgetView,
  data,
  type ExpenseView,
  ifMatch,
  newKey,
  type ProjectView,
} from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { readDuration, sayDuration } from "@stratum/shared/duration";
import { Button, Check, DateInput, Dialog, Field, Find, Notice, Pick } from "@stratum/ui";
import { hasScene, Scene } from "@stratum/ui/art";
import { useInfiniteQuery, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { KINDS, readPercents, standing } from "./budget-words.ts";
import { api, meQuery, projectQuery, useLiveProject } from "./data.ts";
import { save } from "./files-data.ts";
import { CURRENCIES, readMoney, sayAmount, sayMoney } from "./numbers.ts";
import { Problem, Section, Sure } from "./parts.tsx";
import { Loading, ProjectHead } from "./project.tsx";
import { onDay } from "./projects.tsx";
import { RateCardBox } from "./rate-card.tsx";
import { type Attached, ReceiptOf } from "./receipt.tsx";
import { budgetQuery, expensesQuery, projectRatesQuery, reloadTime } from "./time.ts";
import { sayTime } from "./time-lines.tsx";

export function Budget({ org, project }: { org: string; project: string }) {
  const { data: me } = useSuspenseQuery(meQuery);
  useLiveProject(org, project, me.user.id);
  const { data: view, error } = useQuery(projectQuery(org, project));
  if (error) throw error;
  if (!view) return <Loading />;
  const sees = view.actions.includes("can_view_budget");
  return (
    <section className="sheet" aria-labelledby="project-name">
      <ProjectHead org={org} view={view} page="Budget" />
      {sees && <Use org={org} view={view} />}
      {sees && <Rates org={org} view={view} />}
      <Expenses org={org} view={view} me={me.user.id} />
    </section>
  );
}

// --- the budget ---------------------------------------------------------------

function Use({ org, view }: { org: string; view: ProjectView }) {
  const { data: budget, error } = useQuery(budgetQuery(org, view.id));
  const [editing, setEditing] = useState(false);
  if (error && !budget) throw error;
  if (!budget) return <Loading what="the budget" />;
  const now = standing(budget);
  const { used } = budget;
  const changes = budget.may_change && !view.archived_at;
  const noBudgetArt = !now && hasScene("budget-none");
  return (
    <Section
      title="Budget"
      about={`${KINDS[budget.kind]}. Everything logged counts, approved or not.`}
      solid={noBudgetArt}
    >
      {now ? (
        <Meter budget={budget} />
      ) : (
        <>
          {noBudgetArt && (
            <div className="spot-art" aria-hidden="true">
              <Scene name="budget-none" />
            </div>
          )}
          <p>No budget is agreed yet. {sayTime(used.seconds)} worked so far.</p>
        </>
      )}
      <dl className="record">
        <dt>Time</dt>
        <dd>
          {sayTime(used.seconds)}, {sayTime(used.billable_seconds)} billable,{" "}
          {sayTime(used.approved_seconds)} approved
        </dd>
        {budget.currency && (
          <>
            <dt>Worth</dt>
            <dd>{sayMoney(used.time_minor, budget.currency)}</dd>
            <dt>Expenses</dt>
            <dd>{sayMoney(used.expense_minor, budget.currency)}</dd>
          </>
        )}
      </dl>
      {used.unpriced_seconds > 0 && budget.kind !== "non_billable" && (
        <Notice>
          <p>
            {sayTime(used.unpriced_seconds)} of billable time has no rate, so it is not in the money
            above. Add a rate below.
          </p>
        </Notice>
      )}
      {changes && (
        <Button
          tip="How the client pays, how much is agreed, and when to be warned"
          onPress={() => setEditing(true)}
        >
          {now ? "Change budget" : "Set a budget"}
        </Button>
      )}
      <Dialog title="Budget" isOpen={editing} onClose={() => setEditing(false)}>
        <EditBudget org={org} project={view.id} budget={budget} onDone={() => setEditing(false)} />
      </Dialog>
    </Section>
  );
}

/** A scale like that on a drawing, with a tick at each level that is told. */
function Meter({ budget }: { budget: BudgetView }) {
  const now = standing(budget);
  if (!now) return null;
  const whole = Math.max(100, now.percent, ...budget.thresholds.map((t) => t.percent));
  const at = (percent: number) => `${(100 * Math.min(percent, whole)) / whole}%`;
  return (
    <div className="budget" data-over={now.over || undefined}>
      <p className="budget-now">
        <strong>{now.percent}%</strong> used: {now.used} of {now.of}.{" "}
        {now.over ? `${now.left} over.` : `${now.left} left.`}
      </p>
      <div className="budget-scale" aria-hidden="true">
        <span className="budget-track">
          <span className="budget-fill" style={{ width: at(Math.max(0, now.percent)) }} />
        </span>
        {budget.thresholds.map((t) => (
          <span
            key={t.percent}
            className="budget-tick"
            data-reached={t.reached_at !== null || undefined}
            style={{ left: at(t.percent) }}
          />
        ))}
      </div>
      {budget.thresholds.length > 0 && (
        <p className="quiet">
          Leads and managers are told at {budget.thresholds.map((t) => `${t.percent}%`).join(", ")}.
        </p>
      )}
    </div>
  );
}

const MEASURES = [
  { id: "money", text: "Money" },
  { id: "hours", text: "Hours" },
  { id: "none", text: "Nothing agreed yet" },
] as const;
const CHOICES = Object.entries(KINDS).map(([id, text]) => ({ id: id as keyof typeof KINDS, text }));

interface EditProps {
  org: string;
  project: string;
  budget: BudgetView;
  onDone: () => void;
}

function EditBudget({ org, project, budget, onDone }: EditProps) {
  // As it was when the dialog opened: hours that come in meanwhile change nothing here
  const [kind, setKind] = useState(budget.kind);
  const [currency, setCurrency] = useState<string | null>(budget.currency);
  const [measure, setMeasure] = useState<"money" | "hours" | "none">(
    budget.seconds ? "hours" : budget.amount_minor || budget.version === 0 ? "money" : "none",
  );
  const [typed, setTyped] = useState(
    budget.seconds
      ? sayDuration(budget.seconds)
      : budget.amount_minor && budget.currency
        ? sayAmount(budget.amount_minor, budget.currency)
        : "",
  );
  const [levels, setLevels] = useState(budget.thresholds.map((t) => t.percent).join(", "));
  const { busy, problem, run } = useAction();
  const against = useVersion(budget.version);
  const amount = measure === "money" && currency ? readMoney(typed, currency) : null;
  const seconds = measure === "hours" ? readDuration(typed) : null;
  const value = measure === "money" ? amount : seconds;
  const enough = measure === "hours" ? 3600 : 1;
  const fits = measure === "none" || (typeof value === "number" && value >= enough);
  const thresholds = readPercents(levels);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        if (!currency || !fits || !thresholds) return;
        void run(async () => {
          await against((version) =>
            api.PUT("/v1/orgs/{org_id}/projects/{project_id}/budget", {
              params: {
                path: { org_id: org, project_id: project },
                header: { "if-match": ifMatch(version) },
              },
              body: {
                kind,
                currency,
                thresholds,
                amount_minor: amount ?? null,
                seconds: seconds ?? null,
              },
            }),
          );
          await reloadTime(org);
          onDone();
        });
      }}
    >
      <Pick
        label="The client pays"
        help="Fixed price exports hours at zero. Not billed keeps the project out of Billing"
        value={kind}
        choices={CHOICES}
        onChange={setKind}
      />
      <Find
        label="Currency"
        help="Cannot change once expenses or approved time are recorded in it"
        value={currency}
        choices={CURRENCIES}
        onChange={setCurrency}
      />
      <Pick
        label="Budget in"
        help="Money counts billable time and expenses. Hours count all time worked"
        value={measure}
        choices={[...MEASURES]}
        onChange={(m) => {
          setMeasure(m);
          setTyped("");
        }}
      />
      {measure !== "none" && (
        <Field
          label={measure === "money" ? `Amount${currency ? ` in ${currency}` : ""}` : "Hours"}
          hint={measure === "money" ? "Like 12,500" : "Like 120"}
          value={typed}
          onChange={setTyped}
          error={
            typed && !fits
              ? measure === "money"
                ? "Write an amount, like 12,500"
                : "Write at least one hour, like 120"
              : null
          }
          maxLength={30}
        />
      )}
      <Field
        label="Tell leads and managers at"
        help="They are notified once at each level. More than 100 works too"
        hint="Percent used, like 80, 100"
        value={levels}
        onChange={setLevels}
        error={thresholds ? null : "Write whole percents between 1 and 500, like 80, 100"}
        maxLength={60}
      />
      <Problem>{problem}</Problem>
      <div className="row">
        <Button type="submit" kind="primary" isDisabled={busy || !currency || !fits || !thresholds}>
          Save budget
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

// --- rates --------------------------------------------------------------------

function Rates({ org, view }: { org: string; view: ProjectView }) {
  const { data: rates, error } = useQuery(projectRatesQuery(org, view.id));
  if (error && !rates) throw error;
  if (!rates) return null;
  const own = rates.cards.find((c) => c.project_id);
  const others = rates.cards.filter((c) => !c.project_id);
  const changes = rates.may_change && !view.archived_at;
  return (
    <Section
      title="Rates"
      about="A rate of this project counts first, then one of its client, then the usual one."
    >
      {!rates.currency && <p>Give the project a client or a budget first, to know its currency.</p>}
      {rates.currency && (own || changes) && (
        <RateCardBox
          title="This project"
          org={org}
          card={own ?? null}
          subject={{ project_id: view.id }}
          currency={rates.currency}
          may={changes}
        />
      )}
      {others.map((c) => (
        <RateCardBox
          key={c.id}
          title={c.client_name ?? "Usual rates"}
          org={org}
          card={c}
          subject={{}}
          currency={c.currency}
          may={false}
        />
      ))}
      {rates.currency && rates.cards.length === 0 && !changes && <p>No rates are set.</p>}
    </Section>
  );
}

// --- expenses -----------------------------------------------------------------

function Expenses({ org, view, me }: { org: string; view: ProjectView; me: string }) {
  const list = useInfiniteQuery(expensesQuery(org, view.id));
  const [open, setOpen] = useState<ExpenseView | "new" | null>(null);
  const { busy, problem, run } = useAction();
  if (list.error && !list.data) throw list.error;
  if (!list.data) return <Loading what="the expenses" />;
  const all = list.data.pages.flatMap((p) => p.items);
  const currency = list.data.pages[0]?.currency ?? null;
  const adds = view.actions.includes("can_log_time") && !view.archived_at;
  const approves = view.actions.includes("can_approve_time");
  const decide = (x: ExpenseView, what: "approve" | "reopen") =>
    void run(async () => {
      const params = {
        path: { org_id: org, expense_id: x.id },
        header: { "if-match": ifMatch(x.version) },
      };
      try {
        await (what === "approve"
          ? api.POST("/v1/orgs/{org_id}/expenses/{expense_id}/approve", { params })
          : api.POST("/v1/orgs/{org_id}/expenses/{expense_id}/reopen", { params }));
      } finally {
        await reloadTime(org);
      }
    });
  return (
    <Section
      title="Expenses"
      about={
        view.actions.includes("can_view_budget")
          ? "What was spent for this project."
          : "What you spent for this project."
      }
    >
      {all.length === 0 && <p>None yet.</p>}
      {all.length > 0 && (
        <ul className="lines lines-tools expenses-list" aria-label="Expenses">
          {all.map((x) => (
            <li key={x.id}>
              <div>
                <p className="line-title">{x.description}</p>
                <p className="quiet">
                  {sayMoney(x.amount_minor, x.currency)}, {onDay(x.spent_on)}, {x.person}.{" "}
                  {x.billed ? "Billed" : x.approved_at ? "Approved" : "Not approved"}
                  {!x.billable && ", not billable"}
                </p>
                {x.receipt && x.receipt.state !== "ready" && (
                  <p className="file-state" data-state={x.receipt.state}>
                    {x.receipt.state === "scanning"
                      ? "The receipt is being checked for viruses"
                      : "The receipt was blocked by the virus check"}
                  </p>
                )}
              </div>
              <div className="row">
                {x.receipt && x.receipt.number !== null && (
                  <Button
                    kind="quiet"
                    aria-label={`Receipt of ${x.description}`}
                    tip="Saves the receipt to your device"
                    isDisabled={busy}
                    onPress={() => void run(() => saveReceipt(org, x.receipt))}
                  >
                    Receipt
                  </Button>
                )}
                {!x.approved_at && x.user_id === me && adds && (
                  <Button
                    kind="quiet"
                    aria-label={`Change ${x.description}`}
                    onPress={() => setOpen(x)}
                  >
                    Change
                  </Button>
                )}
                {approves && !x.approved_at && (
                  <Button
                    kind="quiet"
                    aria-label={`Approve ${x.description}`}
                    tip="Locks the expense. If it is billable, it can then be billed"
                    isDisabled={busy}
                    onPress={() => decide(x, "approve")}
                  >
                    Approve
                  </Button>
                )}
                {approves && x.approved_at && !x.billed && (
                  <Button
                    kind="quiet"
                    aria-label={`Take back the approval of ${x.description}`}
                    tip="Opens the expense for changes again. Possible until it is billed"
                    isDisabled={busy}
                    onPress={() => decide(x, "reopen")}
                  >
                    Take back
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <Problem>{problem}</Problem>
      {list.hasNextPage && (
        <Button isDisabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
          Show older
        </Button>
      )}
      {adds &&
        (currency ? (
          <Button
            tip="Something you paid for this project, with its receipt if you have one"
            onPress={() => setOpen("new")}
          >
            Add expense
          </Button>
        ) : (
          <p className="quiet">The project needs a client or a budget before it has a currency.</p>
        ))}
      <Dialog
        title={open === "new" ? "New expense" : "Change expense"}
        isOpen={open !== null}
        onClose={() => setOpen(null)}
      >
        {open && currency && (
          <EditExpense
            org={org}
            project={view.id}
            currency={currency}
            expense={open === "new" ? null : open}
            onDone={() => setOpen(null)}
          />
        )}
      </Dialog>
    </Section>
  );
}

const saveReceipt = async (org: string, receipt: ExpenseView["receipt"]) => {
  if (receipt && receipt.number !== null) await save(org, receipt, receipt.number);
};

interface EditExpenseProps {
  org: string;
  project: string;
  currency: string;
  expense: ExpenseView | null;
  onDone: () => void;
}

function EditExpense({ org, project, currency, expense, onDone }: EditExpenseProps) {
  const [what, setWhat] = useState(expense?.description ?? "");
  const [typed, setTyped] = useState(expense ? sayAmount(expense.amount_minor, currency) : "");
  const [on, setOn] = useState<string | null>(expense?.spent_on ?? today());
  const [billable, setBillable] = useState(expense?.billable ?? true);
  const [receipt, setReceipt] = useState<Attached | null>(expense?.receipt ?? null);
  const [waiting, setWaiting] = useState(false);
  const [removing, setRemoving] = useState(false);
  const attempt = useRef({ what: "", key: "" });
  const { busy, problem, run } = useAction();
  const against = useVersion(expense?.version ?? 0);
  const amount = readMoney(typed, currency);
  const fits = typeof amount === "number" && amount > 0;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!fits || !on || !what.trim()) return;
    const body = {
      ...{ description: what.trim(), amount_minor: amount, spent_on: on, billable },
      ...(receipt?.id === expense?.receipt?.id ? {} : { receipt_id: receipt?.id ?? null }),
    };
    void run(async () => {
      if (expense) {
        await against((version) =>
          data(
            api.PATCH("/v1/orgs/{org_id}/expenses/{expense_id}", {
              params: {
                path: { org_id: org, expense_id: expense.id },
                header: { "if-match": ifMatch(version) },
              },
              body,
            }),
          ),
        );
      } else {
        const now = JSON.stringify(body);
        if (attempt.current.what !== now) attempt.current = { what: now, key: newKey() };
        await api.POST("/v1/orgs/{org_id}/expenses", {
          params: { path: { org_id: org }, header: { "idempotency-key": attempt.current.key } },
          body: { ...body, project_id: project, currency },
        });
      }
      await reloadTime(org);
      onDone();
    });
  };
  return (
    <>
      <form className="stack" onSubmit={submit}>
        <Field label="What for" value={what} onChange={setWhat} maxLength={500} isRequired />
        <Field
          label={`Amount in ${currency}`}
          value={typed}
          onChange={setTyped}
          error={typed && !fits ? "Write an amount, like 42.50" : null}
          maxLength={30}
        />
        <DateInput label="Day" value={on} onChange={setOn} />
        <Check
          help="Untick it for costs that the client does not pay for"
          isSelected={billable}
          onChange={setBillable}
        >
          Billable to the client
        </Check>
        <ReceiptOf {...{ org, project, receipt }} onChange={setReceipt} onWaiting={setWaiting} />
        <Problem>{problem}</Problem>
        <div className="row">
          <Button
            type="submit"
            kind="primary"
            tip="Leads and managers see it too. You can change it until it is approved"
            isDisabled={busy || waiting || !fits || !on || !what.trim()}
          >
            Save expense
          </Button>
          {expense && <Button onPress={() => setRemoving(true)}>Delete</Button>}
          <Button kind="quiet" onPress={onDone}>
            Cancel
          </Button>
        </div>
      </form>
      {expense && (
        <Sure
          title="Delete this expense?"
          button="Delete expense"
          isOpen={removing}
          onClose={() => setRemoving(false)}
          onSure={async () => {
            await api.DELETE("/v1/orgs/{org_id}/expenses/{expense_id}", {
              params: { path: { org_id: org, expense_id: expense.id } },
            });
            await reloadTime(org);
            onDone();
          }}
        >
          <p>It cannot be brought back.</p>
        </Sure>
      )}
    </>
  );
}
