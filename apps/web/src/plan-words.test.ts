import type { PlanOffer, PlanView } from "@stratum/api-client";
import { expect, test } from "vitest";
import { sayPrice, sayStanding, whatStops } from "./plan-words.ts";

const plan: PlanView = {
  plan: "business",
  features: ["budgets", "single_sign_on", "time_approval"],
  ends_at: null,
  over: false,
  people: { used: 4, most: null },
  guests: { used: 2, most: 40 },
  storage: { used: 1e9, most: 200e9 },
  sells: true,
  can_pay: true,
  bought: null,
};
const team: PlanOffer = {
  plan: "team",
  features: [],
  people: 50,
  storage_a_person: 10e9,
  guests_a_person: 10,
  prices: [],
};

test("prices leave out cents that are nothing", () => {
  expect(sayPrice(1500, "USD")).toMatch(/15$/);
  expect(sayPrice(1250, "USD", 3)).toMatch(/37[.,]50/);
  expect(sayPrice(1250, "USD", 2)).toMatch(/25$/);
  // No minor unit at all
  expect(sayPrice(1500, "JPY", 2)).toMatch(/3[.,]?000/);
});

test("the standing says what comes next", () => {
  const ends_at = "2027-01-26T12:00:00Z";
  expect(sayStanding({ ...plan, plan: "trial", ends_at })).toMatch(/^Free until/);
  expect(sayStanding({ ...plan, plan: "trial", ends_at, over: true })).toBe("The trial is over");
  expect(sayStanding({ ...plan, ends_at, over: true })).toBe("The subscription has ended");
  expect(sayStanding(plan)).toBe("No end date");
});

test("a smaller plan names only what would really stop", () => {
  expect(whatStops(plan, team)).toHaveLength(3);
  expect(whatStops({ ...plan, features: [] }, team)).toEqual([]);
  const full = { people: { used: 51, most: null }, storage: { used: 600e9, most: null } };
  expect(whatStops({ ...plan, features: [], ...full }, team)).toHaveLength(2);
});
