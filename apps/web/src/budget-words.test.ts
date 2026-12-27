import type { BudgetView } from "@stratum/api-client";
import { expect, test } from "vitest";
import { readPercents, standing } from "./budget-words.ts";

const used = {
  seconds: 36_000,
  billable_seconds: 36_000,
  approved_seconds: 0,
  time_minor: 80_000,
  expense_minor: 2_999,
  unpriced_seconds: 0,
};
const budget = (values: Partial<BudgetView>): BudgetView => ({
  kind: "time_and_materials",
  currency: "EUR",
  amount_minor: null,
  seconds: null,
  thresholds: [],
  version: 1,
  used,
  may_change: true,
  ...values,
});

test("use never says more than what was reached", () => {
  // 82.999% is not 83 yet
  expect(standing(budget({ amount_minor: 100_000 }))?.percent).toBe(82);
  expect(standing(budget({ seconds: 18_000 }))).toMatchObject({ percent: 200, over: true });
  expect(standing(budget({}))).toBeNull();
});

test("levels are read however people part them", () => {
  expect(readPercents("100, 80 %")).toEqual([80, 100]);
  expect(readPercents("50;50")).toEqual([50]);
  expect(readPercents("")).toEqual([]);
  expect(readPercents("0")).toBeUndefined();
  expect(readPercents("most")).toBeUndefined();
});
