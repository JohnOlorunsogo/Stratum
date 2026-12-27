import { createContext, use } from "react";

export const Here = createContext<string | null>(null);

/** The organization that is open. The router leaves its part of the address out of a tab that is
 * reached by a tap, so no screen reads it there. */
export function useHere(): string {
  const org = use(Here);
  if (!org) throw new Error("No organization is open here");
  return org;
}
