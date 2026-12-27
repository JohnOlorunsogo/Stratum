import type { BudgetView } from "@stratum/api-client";
import { sayDuration } from "@stratum/shared/duration";
import { sayMoney } from "./numbers.ts";

export const KINDS = {
  time_and_materials: "Billed by the hour",
  fixed_price: "Fixed price",
  non_billable: "Not billed",
} as const;

export interface Standing {
  /** Of the budget, in whole percent. More than 100 when it is overspent. */
  percent: number;
  used: string;
  of: string;
  left: string;
  over: boolean;
}

/** Null while no budget is agreed. */
export function standing(b: BudgetView): Standing | null {
  const money = b.amount_minor !== null;
  const whole = money ? b.amount_minor : b.seconds;
  if (!whole) return null;
  const used = money ? b.used.time_minor + b.used.expense_minor : b.used.seconds;
  const say = (n: number) => (money ? sayMoney(n, b.currency as string) : sayDuration(n));
  return {
    percent: Math.floor((100 * used) / whole),
    used: say(used),
    of: say(whole),
    left: say(Math.abs(whole - used)),
    over: used > whole,
  };
}

/** "80, 100" as numbers. Undefined when it makes no sense. */
export function readPercents(typed: string): number[] | undefined {
  const parts = typed.split(/[\s,;%]+/).filter(Boolean);
  const all = parts.map(Number);
  if (all.length > 10 || all.some((n) => !Number.isInteger(n) || n < 1 || n > 500))
    return undefined;
  return [...new Set(all)].sort((a, b) => a - b);
}
