/** What is said about AI: how a request ended, what a model can do, and how much was used. */
import type { CoreAiConnectionsConnection as Connection, ModelTest } from "@stratum/api-client";

/** Why no draft came of a request, and what the person can do. */
const WHY: Record<string, string> = {
  off: "AI was switched off while it worked.",
  no_access: "You may no longer post a status here.",
  no_model: "The model that was chosen can no longer do this. An administrator can choose another.",
  late: "It waited too long for its turn. Try again.",
  too_much: "It needed more than one request may use. Try again, or write it yourself.",
  no_answer: "The model gave no answer we could use.",
  not_good: "No good draft this time. Our checks found something wrong with each one.",
  crashed: "Something went wrong on our side, several times. Try again later.",
  limit: "The monthly limit for AI is used up. An administrator can raise it.",
  gone: "The model is no longer there. An administrator can choose another.",
  address: "The model can no longer be reached at its address. An administrator can look at it.",
  key: "The provider refused the key. An administrator can connect the model again.",
  model: "The provider no longer knows this model. An administrator can connect another.",
  money: "The account at the provider has no credit left. An administrator can look at it.",
  busy: "The model was too busy to answer. Try again in some minutes.",
  slow: "The model did not finish within two minutes. Try again.",
  down: "The model could not be reached. Try again in some minutes.",
};
export const sayWhy = (why: string | null): string =>
  WHY[why ?? ""] ?? "The model did not answer as expected. Try again.";

/** After these, what was gathered still helps someone who writes it themself. */
export const leavesFacts = (why: string | null): boolean =>
  why === "not_good" || why === "no_answer";

export const LEVELS: Record<NonNullable<ModelTest["level"]>, string> = {
  not_enough: "Cannot do enough",
  basic: "For drafts and summaries",
  full: "For everything but pictures",
  pictures: "For everything",
};

type Able = Pick<Connection, "used" | "gone"> & { test: Pick<ModelTest, "level"> };

/** Whether drafts can come from it. */
export const isAble = ({ gone, test }: Able): boolean =>
  !gone && test.level !== null && test.level !== "not_enough";

/** What it does here. `works`: AI is on, and in the plan. */
export function sayPart(model: Able, works: boolean): string {
  if (!model.used) return "Not used";
  return works && isAble(model) ? "Does the work" : "Chosen";
}

const FEATURES: Record<string, string> = {
  status_draft: "Status drafts",
  model_test: "Model tests",
};
export const sayFeature = (name: string): string => FEATURES[name] ?? "Something else";

/** Where the texts go. */
export function placeOf(c: Pick<Connection, "address" | "box">): string {
  if (c.box) return c.box;
  try {
    return new URL(c.address ?? "").host;
  } catch {
    return c.address ?? "";
  }
}

const number = new Intl.NumberFormat();
export const sayTokens = (n: number): string => number.format(n);

/** However people part the thousands. Undefined when it is no whole number that the API takes. */
export function readTokens(typed: string): number | undefined {
  const text = typed.trim();
  if (!/^(\d+|\d{1,3}([.,'’\s]\d{3})+)$/.test(text)) return undefined;
  const found = Number(text.replace(/\D/g, ""));
  return found <= 1e12 ? found : undefined;
}
