import { expect, test } from "vitest";
import { coreOf } from "./summary-core.ts";

test("plan is zero without tasks and done over total otherwise", () => {
  expect(coreOf({ tasks: 0, tasksDone: 0, hasClient: false })).toEqual({ plan: 0 });
  expect(coreOf({ tasks: 8, tasksDone: 2, hasClient: false })).toEqual({ plan: 0.25 });
  expect(coreOf({ tasks: 4, tasksDone: 4, hasClient: false })).toEqual({ plan: 1 });
});

test("budget is capped at 1 and left out when absent or hidden", () => {
  expect(coreOf({ tasks: 4, tasksDone: 1, budgetPercent: null, hasClient: false })).toEqual({
    plan: 0.25,
  });
  expect(coreOf({ tasks: 4, tasksDone: 1, budgetPercent: 65, hasClient: false })).toEqual({
    plan: 0.25,
    budget: 0.65,
  });
  expect(coreOf({ tasks: 4, tasksDone: 1, budgetPercent: 140, hasClient: false })).toEqual({
    plan: 0.25,
    budget: 1,
  });
});

test("approval counts decided items and is left out without a client or approvals", () => {
  expect(
    coreOf({
      tasks: 5,
      tasksDone: 5,
      hasClient: false,
      approvals: ["approved"],
    }),
  ).toEqual({ plan: 1 });
  expect(
    coreOf({
      tasks: 5,
      tasksDone: 5,
      hasClient: true,
      approvals: [],
    }),
  ).toEqual({ plan: 1 });
  expect(
    coreOf({
      tasks: 5,
      tasksDone: 2,
      budgetPercent: 50,
      hasClient: true,
      approvals: ["approved", "asked", "changes_requested", null],
    }),
  ).toEqual({
    plan: 0.4,
    budget: 0.5,
    approval: 0.5,
  });
});

test("time is always left out on Overview", () => {
  const layers = coreOf({
    tasks: 10,
    tasksDone: 3,
    budgetPercent: 80,
    hasClient: true,
    approvals: ["approved"],
  });
  expect("time" in layers).toBe(false);
});
