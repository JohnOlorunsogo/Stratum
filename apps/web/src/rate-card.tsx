/** What an hour costs, for one person, for a job role, or for everyone else, each from a day on. */
import { data, ifMatch, newKey, type RateCardView } from "@stratum/api-client";
import { today } from "@stratum/shared/day";
import { Button, DateInput, Dialog, Field, Find } from "@stratum/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useAction, useVersion } from "./action.ts";
import { api, membersQuery } from "./data.ts";
import { readMoney, sayAmount, sayMoney } from "./numbers.ts";
import { Problem, Sure } from "./parts.tsx";
import { onDay } from "./projects.tsx";
import { jobRolesQuery, reloadTime } from "./time.ts";

const EVERYONE = "everyone";

interface BoxProps {
  title: string;
  org: string;
  /** None yet when null. */
  card: RateCardView | null;
  /** Whose card a new one is. */
  subject: { client_id?: string; project_id?: string };
  currency: string;
  may: boolean;
}

export function RateCardBox({ title, org, card, subject, currency, may }: BoxProps) {
  const [editing, setEditing] = useState(false);
  const [going, setGoing] = useState(false);
  const now = today();
  return (
    <section className="rate-card" aria-label={`Rates: ${title}`}>
      <header>
        <h3>{title}</h3>
        <span className="code">{currency}</span>
      </header>
      {card && card.rates.length > 0 ? (
        <table className="list">
          <thead>
            <tr>
              <th scope="col">For</th>
              <th scope="col">From</th>
              <th scope="col" className="col-end">
                An hour
              </th>
            </tr>
          </thead>
          <tbody>
            {card.rates.map((r) => (
              <tr key={`${r.user_id} ${r.role_id} ${r.valid_from}`}>
                <th scope="row">{nameOf(card, r.user_id ?? r.role_id)}</th>
                <td>
                  {onDay(r.valid_from)}
                  {r.valid_from > now && <span className="quiet"> to come</span>}
                </td>
                <td className="col-end code">{sayMoney(r.amount_minor, currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="quiet">No rates of its own.</p>
      )}
      {may && (
        <div className="row">
          <Button
            aria-label={`Change rates: ${title}`}
            tip="For a person, a job role or everyone else, each from a day on"
            onPress={() => setEditing(true)}
          >
            {card ? "Change rates" : "Add rates"}
          </Button>
          {card && (
            <Button
              kind="quiet"
              aria-label={`Remove rates: ${title}`}
              onPress={() => setGoing(true)}
            >
              Remove
            </Button>
          )}
        </div>
      )}
      <Dialog title={`Rates: ${title}`} isOpen={editing} onClose={() => setEditing(false)}>
        <EditCard {...{ org, card, subject, currency }} onDone={() => setEditing(false)} />
      </Dialog>
      {card && (
        <Sure
          title={`Remove the rates of ${title}?`}
          button="Remove rates"
          isOpen={going}
          onClose={() => setGoing(false)}
          onSure={async () => {
            await api.DELETE("/v1/orgs/{org_id}/rate-cards/{card_id}", {
              params: { path: { org_id: org, card_id: card.id } },
            });
            await reloadTime(org);
          }}
        >
          <p>
            Time that is not approved yet takes its rate from the next card. Approved time keeps
            what it had.
          </p>
        </Sure>
      )}
    </section>
  );
}

const nameOf = (card: RateCardView, id: string | null) =>
  id ? (card.names[id] ?? "Someone who left") : "Everyone else";

interface Line {
  key: string;
  who: string | null;
  typed: string;
  from: string | null;
}

interface EditProps {
  org: string;
  card: RateCardView | null;
  subject: BoxProps["subject"];
  currency: string;
  onDone: () => void;
}

function EditCard({ org, card, subject, currency, onDone }: EditProps) {
  const { data: members } = useQuery(membersQuery(org));
  const { data: roles } = useQuery(jobRolesQuery(org));
  const [lines, setLines] = useState<Line[]>(() =>
    card?.rates.length
      ? card.rates.map((r) => ({
          key: crypto.randomUUID(),
          who: r.user_id ? `u${r.user_id}` : r.role_id ? `r${r.role_id}` : EVERYONE,
          typed: sayAmount(r.amount_minor, currency),
          from: r.valid_from,
        }))
      : [{ key: crypto.randomUUID(), who: EVERYONE, typed: "", from: today() }],
  );
  const [key] = useState(newKey);
  const { busy, problem, run } = useAction();
  const against = useVersion(card?.version ?? 0);
  if (!members || !roles) return <p role="status">Loading people and job roles</p>;
  const choices = [
    { id: EVERYONE, text: "Everyone else" },
    ...roles.roles.map((r) => ({ id: `r${r.id}`, text: `${r.name} (job role)` })),
    ...members.map((m) => ({ id: `u${m.user_id}`, text: m.name })),
    // Their earlier time still has a price
    ...(card?.rates ?? [])
      .filter((r) => r.user_id && !members.some((m) => m.user_id === r.user_id))
      .map((r) => ({ id: `u${r.user_id}`, text: nameOf(card as RateCardView, r.user_id) })),
  ].filter((c, i, all) => all.findIndex((x) => x.id === c.id) === i);
  const set = (at: string, change: Partial<Line>) =>
    setLines(lines.map((l) => (l.key === at ? { ...l, ...change } : l)));
  const amount = (l: Line) => readMoney(l.typed, currency);
  const good = (l: Line) => {
    const minor = amount(l);
    return l.who && l.from && typeof minor === "number" && minor >= 0;
  };
  const twice = lines.some((l, i) =>
    lines.some((x, j) => j < i && x.who === l.who && x.from === l.from),
  );
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!lines.every(good) || twice) return;
    const rates = lines.map((l) => ({
      user_id: l.who?.startsWith("u") ? l.who.slice(1) : null,
      role_id: l.who?.startsWith("r") ? l.who.slice(1) : null,
      amount_minor: amount(l) as number,
      valid_from: l.from as string,
    }));
    void run(async () => {
      if (card) {
        await against((version) =>
          data(
            api.PUT("/v1/orgs/{org_id}/rate-cards/{card_id}", {
              params: {
                path: { org_id: org, card_id: card.id },
                header: { "if-match": ifMatch(version) },
              },
              body: { rates },
            }),
          ),
        );
      } else {
        await api.POST("/v1/orgs/{org_id}/rate-cards", {
          params: { path: { org_id: org }, header: { "idempotency-key": key } },
          body: { ...subject, currency, rates },
        });
      }
      await reloadTime(org);
      onDone();
    });
  };
  return (
    <form className="stack" onSubmit={submit}>
      {lines.map((l, i) => (
        <fieldset key={l.key} className="contact">
          <legend>Rate {i + 1}</legend>
          <Find
            label="For"
            // Once is enough: every line works the same
            {...(i === 0
              ? {
                  help: "A person’s own rate counts first, then their job role, then everyone else",
                }
              : {})}
            value={l.who}
            choices={choices}
            onChange={(who) => set(l.key, { who })}
          />
          <div className="pair">
            <Field
              label={`An hour, in ${currency}`}
              value={l.typed}
              onChange={(typed) => set(l.key, { typed })}
              error={l.typed && typeof amount(l) !== "number" ? "Write an amount, like 95" : null}
              maxLength={20}
            />
            <DateInput
              label="From"
              {...(i === 0
                ? { help: "Counts for work from this day on, until a newer rate begins" }
                : {})}
              value={l.from}
              onChange={(from) => set(l.key, { from })}
            />
          </div>
          <Button
            kind="quiet"
            aria-label={`Remove rate ${i + 1}`}
            onPress={() => setLines(lines.filter((x) => x.key !== l.key))}
          >
            Remove
          </Button>
        </fieldset>
      ))}
      <Button
        onPress={() =>
          setLines([...lines, { key: crypto.randomUUID(), who: null, typed: "", from: today() }])
        }
      >
        Add rate
      </Button>
      <p className="quiet">
        To raise a rate, add a new one from the day it begins. Approved time keeps the rate it had.
      </p>
      {twice && <Problem>Two rates for the same person or role begin on the same day.</Problem>}
      <Problem>{problem}</Problem>
      <div className="row">
        <Button
          type="submit"
          kind="primary"
          tip="Time that is not approved yet takes the new rates at once"
          isDisabled={busy || twice || !lines.every(good)}
        >
          Save rates
        </Button>
        <Button kind="quiet" onPress={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
