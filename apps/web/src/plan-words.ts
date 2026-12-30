/** What is said about plans and paying for them. */
import type { PlanOffer, PlanView } from "@stratum/api-client";

export const PLANS: Record<PlanView["plan"], string> = {
  trial: "Trial",
  team: "Team",
  business: "Business",
  enterprise: "Enterprise",
};
export const FEATURES: Record<PlanView["features"][number], string> = {
  budgets: "Budgets and rates",
  time_approval: "Approval of hours",
  single_sign_on: "Single sign-on",
  ai: "AI with your own model",
};
export type Every = PlanOffer["prices"][number]["every"];

/** What a plan costs one person, or everyone, each month or year. */
export function sayPrice(amount: number, currency: string, people = 1): string {
  const digits =
    new Intl.NumberFormat("en", { style: "currency", currency }).resolvedOptions()
      .maximumFractionDigits ?? 2;
  const whole = (amount * people) % 10 ** digits === 0;
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    ...(whole ? { minimumFractionDigits: 0, maximumFractionDigits: 0 } : {}),
  }).format((amount * people) / 10 ** digits);
}

const day = new Intl.DateTimeFormat(undefined, { dateStyle: "long" });
export const sayDay = (at: string) => day.format(new Date(at));

/** The one line that says where the organization stands. */
export function sayStanding(p: Pick<PlanView, "plan" | "ends_at" | "over" | "bought">): string {
  if (p.over) return p.plan === "trial" ? "The trial is over" : "The subscription has ended";
  if (p.ends_at)
    return p.plan === "trial" ? `Free until ${sayDay(p.ends_at)}` : `Until ${sayDay(p.ends_at)}`;
  if (p.bought) return `Renews on ${sayDay(p.bought.renews_at)}`;
  return "No end date";
}

/** What someone would miss after moving to a smaller plan. Nothing they have goes away. */
export function whatStops(now: PlanView, to: PlanOffer): string[] {
  const said = now.features.filter((f) => !to.features.includes(f)).map((f) => STOPS[f]);
  if (to.people !== null && now.people.used > to.people)
    said.push(
      `Nobody can be added: ${to.plan === "team" ? "Team" : "this plan"} is for up to ${to.people} people`,
    );
  const people = Math.max(now.people.used, 1);
  if (now.storage.used > to.storage_a_person * people)
    said.push("No file can be uploaded until there is room again");
  if (now.guests.used > to.guests_a_person * people)
    said.push("No client can be invited until there is room again");
  return said;
}
const STOPS: typeof FEATURES = {
  budgets: "Budgets and rates can be read, but not changed",
  time_approval: "Weeks can no longer be submitted or approved",
  single_sign_on: "Single sign-on keeps working, but it can only be loosened or removed",
  ai: "AI stops working",
};
