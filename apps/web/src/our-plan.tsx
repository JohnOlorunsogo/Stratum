/** What the organization has, what it uses of it, and paying for it. */
import { data, type PlanOffer, type PlanView } from "@stratum/api-client";
import { Button, Notice, Pick, Progress } from "@stratum/ui";
import { hasScene, Scene } from "@stratum/ui/art";
import { queryOptions, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useAction } from "./action.ts";
import { api, queries } from "./data.ts";
import { saySize } from "./file-words.ts";
import { Page, Problem, Section, Sure } from "./parts.tsx";
import {
  type Every,
  FEATURES,
  PLANS,
  sayDay,
  sayPrice,
  sayStanding,
  whatStops,
} from "./plan-words.ts";
import { surely } from "./prove.tsx";

export const planQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["our-plan", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/plan", { params: { path: { org_id } } })),
  });
const offersQuery = (org_id: string) =>
  queryOptions({
    queryKey: ["offers", org_id],
    queryFn: () => data(api.GET("/v1/orgs/{org_id}/plan/offers", { params: { path: { org_id } } })),
    staleTime: 600_000,
  });

const reload = (org: string) =>
  Promise.all([
    queries.invalidateQueries({ queryKey: ["our-plan", org] }),
    queries.invalidateQueries({ queryKey: ["me"] }),
  ]);
const at = (org_id: string) => ({ path: { org_id } });

interface Props {
  org: string;
  /** Back from the payment page, with or without having paid. */
  back: "paid" | "closed" | undefined;
}

export function OurPlan({ org, back }: Props) {
  const { data: plan } = useSuspenseQuery(planQuery(org));
  return (
    <Page title="Plan">
      <Back org={org} back={back} bought={Boolean(plan.bought)} />
      <Now plan={plan} />
      {plan.can_pay ? (
        plan.plan === "enterprise" ? (
          <Section title="Changes">
            <p>Your plan was agreed with us. Write to us to change it.</p>
          </Section>
        ) : (
          <Choose key={`${plan.bought?.plan} ${plan.bought?.every}`} org={org} plan={plan} />
        )
      ) : (
        plan.sells && (
          <Section title="Changes">
            <p>Owners, and people with the Billing permission, can change the plan.</p>
          </Section>
        )
      )}
      {plan.can_pay && plan.bought && <Paying org={org} plan={plan} />}
      <Section title="Taking your work with you">
        <p>
          Everything stays yours. Whatever happens to the plan, you can still read all of it and{" "}
          <Link to="/o/$org/projects" params={{ org }}>
            export your projects
          </Link>
          .
        </p>
      </Section>
    </Page>
  );
}

function Back({ org, back, bought }: Props & { bought: boolean }) {
  const { busy, problem, run } = useAction();
  const asked = useRef(false);
  useEffect(() => {
    if (!back || asked.current) return;
    asked.current = true;
    void run(async () => {
      await api.POST("/v1/orgs/{org_id}/plan/payment/check", { params: at(org) });
      await reload(org);
    });
  }, [org, back, run]);
  if (problem) return <Problem>{problem}</Problem>;
  if (back !== "paid") return null;
  return (
    <Notice>
      <p>
        {bought
          ? "Thank you. Your subscription has started."
          : busy
            ? "Looking for your payment…"
            : "Your payment is on its way. This page shows it as soon as it arrives."}
      </p>
    </Notice>
  );
}

function Now({ plan }: { plan: PlanView }) {
  const lines = [
    { name: "People", ...plan.people, say: (n: number) => n.toLocaleString() },
    { name: "Clients", ...plan.guests, say: (n: number) => n.toLocaleString() },
    { name: "Files", ...plan.storage, say: saySize },
  ];
  const endedArt = plan.over && hasScene("plan-ended");
  return (
    <Section title="What you have" solid={endedArt}>
      <div>
        <p className="plan-name">{plan.sells ? PLANS[plan.plan] : "Everything"}</p>
        <p>{plan.sells ? sayStanding(plan) : "Nothing is sold here, and nothing runs out"}</p>
      </div>
      {plan.over && (
        <div className="plan-over-row">
          {endedArt && (
            <div className="spot-art" aria-hidden="true">
              <Scene name="plan-ended" />
            </div>
          )}
          <Notice tone="problem">
            <p>
              Everything can still be read and exported, but nothing can be changed.
              {plan.can_pay && " Choose a plan below to go on."}
            </p>
          </Notice>
        </div>
      )}
      {plan.bought?.failing && !plan.over && (
        <Notice tone="problem">
          <p>
            The last payment failed.
            {plan.can_pay && " Check your card under “Invoices and card” below."}
            {plan.ends_at &&
              ` Without a payment, nothing can be changed after ${sayDay(plan.ends_at)}.`}
          </p>
        </Notice>
      )}
      <ul className="lines">
        {lines.map((l) => (
          <li key={l.name}>
            <span className="line-title">{l.name}</span>
            <span className="plan-use">
              {l.most === null
                ? `${l.say(l.used)}, no limit`
                : `${l.say(l.used)} of ${l.say(l.most)}`}
              {l.most !== null && l.most > 0 && (
                <Progress
                  label={`${l.name} used`}
                  value={Math.min(100, Math.round((l.used / l.most) * 100))}
                />
              )}
            </span>
          </li>
        ))}
        <li>
          <span className="line-title">Includes</span>
          <span className="plan-use">
            {plan.features.map((f) => FEATURES[f]).join(", ") || "Projects, tasks, time and files"}
          </span>
        </li>
      </ul>
    </Section>
  );
}

const EVERY: Record<Every, string> = { month: "Each month", year: "Each year" };

function Choose({ org, plan }: { org: string; plan: PlanView }) {
  const { data: offers, isError, refetch } = useQuery(offersQuery(org));
  const bought = plan.bought;
  const [every, setEvery] = useState<Every>(bought?.every ?? "year");
  const [how, setHow] = useState<"card" | "invoice">("card");
  const [wanted, setWanted] = useState<PlanOffer | null>(null);
  const { busy, problem, run } = useAction();
  const people = Math.max(plan.people.used, 1);

  const buy = async (offer: PlanOffer) => {
    const body = { plan: offer.plan, every, how: every === "year" ? how : "card" } as const;
    const { url } = await surely(() =>
      data(
        api.POST("/v1/orgs/{org_id}/plan/payment", {
          params: at(org),
          body,
        }),
      ),
    );
    if (url) location.assign(url);
    else await reload(org);
  };
  const change = async (offer: PlanOffer) => {
    await surely(() =>
      api.PUT("/v1/orgs/{org_id}/plan", {
        params: at(org),
        body: { plan: offer.plan, every },
      }),
    );
    await reload(org);
  };

  if (isError)
    return (
      <Section title="Choose a plan">
        <Problem>The prices did not load</Problem>
        <Button onPress={() => void refetch()}>Try again</Button>
      </Section>
    );
  const stops = wanted ? whatStops(plan, wanted) : [];
  return (
    <Section
      title={bought ? "Change your plan" : "Choose a plan"}
      about={
        bought
          ? "A change counts at once. What you paid already goes towards it."
          : plan.plan === "trial" && !plan.over
            ? "What is left of your trial stays free."
            : undefined
      }
    >
      {!bought?.by_invoice && (
        <Pick
          label="Pay"
          help="A year is paid in one go. Paying by invoice is only for a year"
          value={every}
          choices={(["year", "month"] as const).map((id) => ({ id, text: EVERY[id] }))}
          onChange={setEvery}
        />
      )}
      {!bought && every === "year" && (
        <Pick
          label="How"
          value={how}
          choices={[
            { id: "card", text: "By card" },
            { id: "invoice", text: "By invoice, within 30 days" },
          ]}
          onChange={setHow}
        />
      )}
      {!offers && <p role="status">Loading the prices</p>}
      {offers && (
        <div className="offers-grid">
          {offers.map((o) => {
            const price = o.prices.find((p) => p.every === every);
            if (!price) return null;
            const mine = bought?.plan === o.plan && bought.every === every;
            const name = PLANS[o.plan];
            const offerScene =
              o.plan === "team" ? "plan-team" : o.plan === "business" ? "plan-business" : undefined;
            return (
              <section
                key={o.plan}
                className="offer"
                data-mine={mine || undefined}
                aria-label={name}
              >
                {offerScene && hasScene(offerScene) && (
                  <div className="offer-art" aria-hidden="true">
                    <Scene name={offerScene} />
                  </div>
                )}
                <div className="offer-head">
                  <h3>{name}</h3>
                  <p>
                    <strong>{sayPrice(price.amount, price.currency)}</strong> a person each {every}
                  </p>
                </div>
                <ul>
                  <li>{o.people === null ? "Any number of people" : `Up to ${o.people} people`}</li>
                  <li>
                    {saySize(o.storage_a_person)} of files and {o.guests_a_person} clients for each
                    person
                  </li>
                  {o.features.length > 0 && (
                    <li>{o.features.map((f) => FEATURES[f]).join(", ")}</li>
                  )}
                </ul>
                <div className="offer-foot">
                  <p>
                    {sayPrice(price.amount, price.currency, people)} each {every} for{" "}
                    {people === 1 ? "you" : `your ${people} people`}, before tax
                  </p>
                  {mine ? (
                    <p className="tag">Your plan</p>
                  ) : (
                    <Button
                      tip={
                        bought
                          ? "Shows the new price and what changes before anything counts"
                          : "You pay on a page of Stripe. We never see your card"
                      }
                      kind={bought ? "plain" : "primary"}
                      isDisabled={busy}
                      onPress={() => {
                        const loses = whatStops(plan, o).length > 0;
                        if (bought || loses || (how === "invoice" && every === "year"))
                          setWanted(o);
                        else void run(() => buy(o));
                      }}
                    >
                      {bought ? `Change to ${name}` : `Buy ${name}`}
                    </Button>
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}
      <Problem>{problem}</Problem>
      <Sure
        title={wanted ? `${bought ? "Change to" : "Buy"} ${PLANS[wanted.plan]}?` : ""}
        button={wanted ? `${bought ? "Change to" : "Buy"} ${PLANS[wanted.plan]}` : ""}
        isOpen={wanted !== null}
        onClose={() => setWanted(null)}
        onSure={async () => {
          if (!wanted) return;
          if (bought) await change(wanted);
          else await buy(wanted);
        }}
      >
        {wanted && <Terms offer={wanted} every={every} people={people} bought={Boolean(bought)} />}
        {!bought && how === "invoice" && every === "year" && (
          <p>We send the invoice by email. It is to be paid within 30 days.</p>
        )}
        {stops.length > 0 && (
          <>
            <p>Nothing you have is removed. From then on:</p>
            <ul>
              {stops.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          </>
        )}
      </Sure>
    </Section>
  );
}

interface TermsProps {
  offer: PlanOffer;
  every: Every;
  people: number;
  bought: boolean;
}

function Terms({ offer, every, people, bought }: TermsProps) {
  const price = offer.prices.find((p) => p.every === every);
  if (!price) return null;
  return (
    <p>
      {sayPrice(price.amount, price.currency, people)} each {every} before tax, for{" "}
      {people === 1 ? "one person" : `${people} people`}. The price follows the number of people.
      {bought && " The difference is on your next invoice."}
    </p>
  );
}

/** For owners of an organization that is closed. They can still see what they pay and stop it. */
export function StillPaying({ org }: { org: string }) {
  const { data: plan } = useQuery(planQuery(org));
  return plan ? <Paying org={org} plan={plan} closed /> : null;
}

function Paying({ org, plan, closed }: { org: string; plan: PlanView; closed?: boolean }) {
  const bought = plan.bought;
  const [ending, setEnding] = useState(false);
  const { busy, problem, run } = useAction();
  if (!bought) return null;
  return (
    <>
      <Section title="Invoices and card" about="At Stripe, who takes the payments for us.">
        <Button
          isDisabled={busy}
          tip="Your page at Stripe, with each invoice and the card that pays"
          onPress={() =>
            void run(async () => {
              const { url } = await surely(() =>
                data(api.POST("/v1/orgs/{org_id}/plan/invoices", { params: at(org) })),
              );
              if (url) location.assign(url);
            })
          }
        >
          Open invoices and card
        </Button>
        <Problem>{problem}</Problem>
      </Section>
      <Section title="Cancelling">
        {bought.ends_at ? (
          <>
            <p>
              {closed
                ? `Cancelled. Nothing more is charged. What is paid lasts until ${sayDay(bought.ends_at)}.`
                : `Cancelled. You have everything until ${sayDay(bought.ends_at)}. After that it can be read and exported, but not changed.`}
            </p>
            {!closed && (
              <Button
                isDisabled={busy}
                tip="Takes back the cancelling. You pay again from the next period on"
                onPress={() =>
                  void run(async () => {
                    await surely(() =>
                      api.POST("/v1/orgs/{org_id}/plan/keep", { params: at(org) }),
                    );
                    await reload(org);
                  })
                }
              >
                Keep the subscription
              </Button>
            )}
          </>
        ) : (
          <Button
            tip="No more is charged. What you paid for lasts to the end of its period"
            onPress={() => setEnding(true)}
          >
            Cancel the subscription
          </Button>
        )}
        <Sure
          title="Cancel the subscription?"
          button="Cancel the subscription"
          isOpen={ending}
          onClose={() => setEnding(false)}
          onSure={async () => {
            await surely(() => api.POST("/v1/orgs/{org_id}/plan/cancel", { params: at(org) }));
            await reload(org);
          }}
        >
          <p>
            {closed
              ? "Nothing more is charged after this. Nothing is deleted."
              : `You have everything until ${sayDay(bought.renews_at)}, which is paid. After that it can be read and exported, but not changed. Nothing is deleted.`}
          </p>
        </Sure>
      </Section>
    </>
  );
}
