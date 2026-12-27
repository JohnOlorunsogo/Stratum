import { ApiError } from "@stratum/api-client";
import { useState } from "react";

/** Went wrong in a way that its own words explain. */
export class Told extends Error {}

export function words(e: unknown): string {
  if (e instanceof ApiError || e instanceof Told) return e.message;
  return "The server did not answer. Try again";
}

/** Something a button does: whether it is running, and what went wrong. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setProblem(null);
    try {
      await action();
      return true;
    } catch (e) {
      setProblem(words(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, problem, run };
}
