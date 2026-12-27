/** How one task waits for another, in words. */
import type { Dependency } from "@stratum/api-client";

type Kind = Dependency["kind"];
/** From the side of the one that waits. */
export const HOW: Record<Kind, string> = {
  FS: "starts after it finishes",
  SS: "starts after it starts",
  FF: "finishes after it finishes",
  SF: "finishes after it starts",
};

const sayGap = (days: number): string =>
  days === 0
    ? ""
    : `, ${Math.abs(days)} working ${Math.abs(days) === 1 ? "day" : "days"} ${days > 0 ? "later" : "earlier"}`;

/** "This one starts after it finishes, 2 working days later", or the same from the other side. */
export const sayLink = (side: "waits_for" | "holds_back", kind: Kind, lag: number): string =>
  (side === "waits_for"
    ? `this one ${HOW[kind]}`
    : `it ${HOW[kind].replace("after it", "after this one")}`) + sayGap(lag);
