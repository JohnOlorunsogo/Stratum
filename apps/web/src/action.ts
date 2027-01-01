import { ApiError } from "@stratum/api-client";
import { NoPasskey } from "@stratum/ui/passkey";
import { useState } from "react";

/** The person decided against it. Nothing to report. */
export class Cancelled extends Error {}

/** Went wrong in a way that its own words explain. */
export class Told extends Error {}

export function words(e: unknown): string {
  if (e instanceof ApiError || e instanceof NoPasskey || e instanceof Told) return e.message;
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
      if (!(e instanceof Cancelled)) setProblem(words(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  /** What they do now has nothing to do with it any more. */
  const clear = () => setProblem(null);
  return { busy, problem, run, clear };
}

/**
 * The version a form changes. When someone else was first, the server says so and what the version
 * is now, so what was typed is still there and saving once more puts it on top.
 */
export function useVersion(first: number) {
  const [version, setVersion] = useState(first);
  async function against<T>(change: (version: number) => Promise<T>): Promise<T> {
    try {
      return await change(version);
    } catch (e) {
      if (e instanceof ApiError && e.status === 412 && e.current) setVersion(e.current.version);
      throw e;
    }
  }
  return against;
}

/** What a page address may say after a visit to Google or Microsoft. */
const PROBLEMS: Record<string, string> = {
  expired: "That took too long, or was already used. Try again",
  sign_in_first:
    "There is already an account for that email. Sign in to it first, then add this way to sign in" +
    " under your account",
  provider_cancelled: "Sign-in was cancelled",
  provider_failed: "The sign-in provider did not answer as expected. Try again",
  provider_no_email: "Your account there has no email address, so it cannot be used here",
  other_person: "That belongs to a different account",
  method_in_use: "That is already used by another account",
  sso_not_member: "You are not a member there yet. Ask an administrator to invite you",
  sso_address:
    "The account you used there has no address at a domain of the organization. Use your work" +
    " account",
  sso_other_account:
    "Another account there was used for this person before. Sign in your own way first, then come" +
    " in through your organization once",
  sso_owner: "Owners sign in with their own passkey or password",
  sso_guest: "You are there as a client. Sign in your own way",
  sso_audience:
    "The answer was meant for another application. Over there, set the audience, also called entity" +
    " ID, to the one shown here",
  sso_clock: "The answer had run out. Check that the clock of the sign-in system is right",
  sso_signature:
    "The answer was not signed with the certificate we know. Load the metadata of the system again",
  too_many_people: "The organization is full. Ask an administrator",
};
export const problemIn = (code: string | undefined): string | null =>
  code ? (PROBLEMS[code] ?? "That did not work. Try again") : null;
