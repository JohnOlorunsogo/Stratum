import type { Task } from "@stratum/api-client";
import { clashes } from "@stratum/shared/changed";
import { expect, test } from "vitest";
import { readMoney, readNumber, sayAmount, sayMoney } from "./numbers.ts";

test("numbers are read the way people write them", () => {
  const good: Record<string, number> = {
    "12": 12,
    "-3.5": -3.5,
    "3,5": 3.5,
    "1,234.5": 1234.5,
    "1.234,5": 1234.5,
    "1 234,5": 1234.5,
    "1'234'567": 1234567,
    "1,234,567": 1234567,
    "1234.567": 1234.567,
    "0,125": 0.125,
  };
  for (const [typed, n] of Object.entries(good)) expect(readNumber(typed, "."), typed).toBe(n);
  expect(readNumber(" ")).toBeNull();
  for (const bad of ["ten", "1,23,4", "12.", "1.2.3", "1,234,56", "5%", "1e5", "9".repeat(16)])
    expect(readNumber(bad, "."), bad).toBeUndefined();
});

test("a lone sign before three digits means what it means where the reader lives", () => {
  expect([readNumber("1,234", "."), readNumber("1.234", ".")]).toEqual([1234, 1.234]);
  expect([readNumber("1,234", ","), readNumber("1.234", ",")]).toEqual([1.234, 1234]);
});

test("money is kept in minor units, and never rounded away", () => {
  expect(readMoney("1,234.56", "EUR", ".")).toBe(123456);
  expect(readMoney("1,234", "EUR", ".")).toBe(123400);
  expect(readMoney("1.1", "EUR", ".")).toBe(110);
  expect(readMoney("0.29", "EUR", ".")).toBe(29);
  expect(readMoney("1050", "JPY", ".")).toBe(1050);
  expect(readMoney("1.5", "KWD", ".")).toBe(1500);
  // Browsers show these without decimals, but the server counts in hundredths
  for (const currency of ["HUF", "IDR", "COP", "PKR"]) {
    expect(readMoney("10,000", currency, "."), currency).toBe(1_000_000);
    expect(readMoney(sayAmount(1_000_050, currency), currency), currency).toBe(1_000_050);
    expect(sayMoney(1_000_050, currency), currency).toMatch(/50/);
  }
  for (const [typed, currency] of [
    ["1.555", "EUR"],
    ["1.5", "JPY"],
  ] as const)
    expect(readMoney(typed, currency, "."), typed).toBeUndefined();
  expect(readMoney(sayAmount(123456, "EUR"), "EUR")).toBe(123456);
});

test("each of a project's own fields clashes only with itself", () => {
  const task = (custom: Task["custom"], title = "x") => ({ title, custom }) as Task;
  const base = task({ a: 1, b: 1 });
  const change = { title: "mine", custom: { a: 2, c: "new" } };
  const names = (theirs: Task) => clashes(base, theirs, change).map(([name]) => name);
  expect(names(task({ a: 1, b: 5 }))).toEqual([]);
  expect(names(task({ b: 1 }))).toEqual(["custom.a"]);
  expect(names(task({ a: 2, b: 1, c: "other" }, "theirs"))).toEqual(["title", "custom.c"]);
});
