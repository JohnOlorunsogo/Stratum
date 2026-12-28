/** Numbers and money as people write them. The API keeps numbers as they are, and money in minor
 * units of its currency. */

import { CURRENCY_DIGITS } from "@stratum/api-client";

/** The largest amount the API takes, and exact in a browser. */
const LARGEST = 1e15;
const MOST_DECIMALS = 10;

const POINT =
  new Intl.NumberFormat().formatToParts(1.5).find((p) => p.type === "decimal")?.value ?? ".";

/** Turns "1,234.5", "1.234,5" and "1 234.5" all into "1234.5". One lone sign, as in "1,234", means
 * what it means where the reader lives. Undefined when it makes no sense. */
function plain(typed: string, point: string): string | undefined {
  const text = typed.replace(/[\s'’]/g, "").replace("−", "-");
  const signs: string[] = text.match(/[.,]/g) ?? [];
  const last = signs.at(-1);
  if (!last) return /^-?\d+$/.test(text) ? text : undefined;
  const lone = signs.length === 1 && /^-?[1-9]\d{0,2}[.,]\d{3}$/.test(text);
  const decimal = lone ? last === point : signs.indexOf(last) === signs.length - 1;
  const [whole, rest] = decimal
    ? [text.slice(0, text.lastIndexOf(last)), text.slice(text.lastIndexOf(last) + 1)]
    : [text, ""];
  const group = signs[0] as string;
  if (whole.includes(".") && whole.includes(",")) return undefined;
  const groups = whole.split(group);
  const fits =
    groups.length === 1
      ? /^-?\d+$/.test(whole)
      : /^-?\d{1,3}$/.test(groups[0] ?? "") && groups.slice(1).every((g) => /^\d{3}$/.test(g));
  if (!fits || (decimal && !/^\d+$/.test(rest))) return undefined;
  return groups.join("") + (decimal ? `.${rest}` : "");
}

function read(typed: string, decimals: number, point: string): number | null | undefined {
  if (!typed.trim()) return null;
  const text = plain(typed, point);
  if (text === undefined || (text.split(".")[1] ?? "").length > decimals) return undefined;
  const number = Number(text);
  return Math.abs(number) <= LARGEST ? number : undefined;
}

export const readNumber = (typed: string, point = POINT) => read(typed, MOST_DECIMALS, point);

const NUMBER = new Intl.NumberFormat(undefined, { maximumFractionDigits: MOST_DECIMALS });
export const sayNumber = (n: number) => NUMBER.format(n);

/** From the server, and never from the browser: that shows a forint or a rupiah without the minor
 * units in which the server counts, so an amount would be a hundred times off. */
const digits = (currency: string) => CURRENCY_DIGITS[currency] ?? 2;
const fraction = (currency: string) => ({
  minimumFractionDigits: digits(currency),
  maximumFractionDigits: digits(currency),
});

export function readMoney(typed: string, currency: string, point = POINT) {
  const major = read(typed, digits(currency), point);
  if (typeof major !== "number") return major;
  const minor = Math.round(major * 10 ** digits(currency));
  return Math.abs(minor) <= LARGEST ? minor : undefined;
}

/** Without the currency, for a box that says it beside. */
export const sayAmount = (minor: number, currency: string) =>
  new Intl.NumberFormat(undefined, fraction(currency)).format(minor / 10 ** digits(currency));

export const sayMoney = (minor: number, currency: string) =>
  new Intl.NumberFormat(undefined, { style: "currency", currency, ...fraction(currency) }).format(
    minor / 10 ** digits(currency),
  );

/** Rounded, for where the size matters and not the last digit: "€48K". */
export const sayRoughly = (minor: number, currency: string) =>
  new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    notation: "compact",
    minimumFractionDigits: 0,
    maximumFractionDigits: 1,
  }).format(minor / 10 ** digits(currency));

const names = new Intl.DisplayNames(undefined, { type: "currency" });
export const currencyName = (id: string) => names.of(id) ?? id;
export const CURRENCIES = Intl.supportedValuesOf("currency").map((id) => ({
  id,
  text: `${id} ${currencyName(id)}`,
}));
