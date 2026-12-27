/**
 * The session on this phone. The app never sees how someone signs in: our own page does that in the
 * phone's browser, and hands back a code that only this app can use (RFC 8252).
 */
import type { PhoneTokens } from "@stratum/api-client";
import { CryptoDigestAlgorithm, CryptoEncoding, digestStringAsync } from "expo-crypto";
import { openAuthSessionAsync } from "expo-web-browser";
import { useSyncExternalStore } from "react";
import { Told } from "./action.ts";
import { forget, read, write } from "./keep.ts";
import { AGENT, SERVER } from "./server.ts";

interface Kept {
  refresh: string;
  /** The name of a refresh whose reply never came. It has to be asked for again by that name. */
  attempt: string | null;
}
interface Pending {
  verifier: string;
  state: string;
}

const BACK = "stratum://signed-in";
/** Asked for a little early, so it does not run out on its way. */
const EARLY = 30_000;

export type Standing = "unknown" | "in" | "out";
let standing: Standing = "unknown";
let access: { token: string; until: number } | null = null;
const watchers = new Set<() => void>();

function stand(now: Standing): void {
  standing = now;
  for (const w of watchers) w();
}
const watch = (w: () => void) => {
  watchers.add(w);
  return () => watchers.delete(w);
};
export const useStanding = () => useSyncExternalStore(watch, () => standing);
/** Counts the sessions this phone has opened since the app began. */
let opened = 0;
export const useOpened = () => useSyncExternalStore(watch, () => opened);

export async function start(): Promise<void> {
  stand((await read<Kept>("session")) ? "in" : "out");
}

/** Everything of this person goes from the phone. */
export async function end(): Promise<void> {
  access = null;
  await forget("session");
  stand("out");
}

async function take(t: PhoneTokens): Promise<void> {
  await write("session", { refresh: t.refresh, attempt: null } satisfies Kept);
  if (t.device) await write("device", t.device);
  access = { token: t.access, until: Date.now() + t.expires_in * 1000 - EARLY };
}

const post = (path: string, body: object) =>
  fetch(`${SERVER}/v1/auth/${path}`, {
    method: "POST",
    headers: { "content-type": "application/json", "user-agent": AGENT },
    body: JSON.stringify(body),
    credentials: "omit",
  });

/** Ends a session on the server. Without a connection it can be ended from another device. */
export const signOutOn = (token: string) =>
  fetch(`${SERVER}/v1/auth/sign-out`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "user-agent": AGENT },
    credentials: "omit",
  }).catch(() => undefined);

// --- continuing ---------------------------------------------------------------

let refreshing: Promise<boolean> | null = null;

/** One for all who ask at the same time. False when there is no session to continue. */
export function refresh(): Promise<boolean> {
  refreshing ??= refreshOnce().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function refreshOnce(): Promise<boolean> {
  const kept = await read<Kept>("session");
  if (!kept) {
    if (standing === "in") stand("out");
    return false;
  }
  const attempt = kept.attempt ?? crypto.randomUUID();
  // Written down first: if the reply is lost, only this name gets it again
  if (!kept.attempt) await write("session", { ...kept, attempt } satisfies Kept);
  let reply: Response;
  try {
    reply = await post("phone-sessions/refresh", { refresh: kept.refresh, attempt });
  } catch {
    return false;
  }
  // Only a clear no ends the session. A server that is struggling does not
  if (reply.status === 401) await end();
  if (!reply.ok) return false;
  await take((await reply.json()) as PhoneTokens);
  return true;
}

export async function accessToken(): Promise<string | null> {
  if (!access || access.until < Date.now()) await refresh();
  return access?.token ?? null;
}

// --- signing in ---------------------------------------------------------------

const forUrl = (base64: string) =>
  base64.replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
const random = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");

/** False when the person closed the page. */
export async function signIn(): Promise<boolean> {
  const pending: Pending = { verifier: random(), state: random() };
  // Android may stop the app while the browser is open, and start it again with the answer
  await write("pending", pending);
  const challenge = forUrl(
    await digestStringAsync(CryptoDigestAlgorithm.SHA256, pending.verifier, {
      encoding: CryptoEncoding.BASE64,
    }),
  );
  const page = `${SERVER}/phone?${new URLSearchParams({ challenge, state: pending.state })}`;
  const back = await openAuthSessionAsync(page, BACK);
  if (back.type === "success") {
    const said = new URLSearchParams(back.url.split("?")[1] ?? "");
    return finish(said.get("code"), said.get("state"));
  }
  return standing === "in";
}

let finishing: Promise<boolean> | null = null;

/** With what the page led back with. It can arrive twice: here, and as a link to open. */
export function finish(code: string | null, state: string | null): Promise<boolean> {
  finishing ??= finishOnce(code, state).finally(() => {
    finishing = null;
  });
  return finishing;
}

async function finishOnce(code: string | null, state: string | null): Promise<boolean> {
  const pending = await read<Pending>("pending");
  // Not an answer to what this app asked: someone else's link must not sign anyone in here
  if (!pending || !code || state !== pending.state) return standing === "in";
  await forget("pending");
  const reply = await post("phone-sessions", {
    code,
    verifier: pending.verifier,
    device: await read<string>("device"),
  });
  if (!reply.ok) throw new Told("That took too long, or was already used. Try again");
  const before = access?.token;
  await take((await reply.json()) as PhoneTokens);
  // Signed in again: the session it replaces is not left open on the server
  if (before) void signOutOn(before);
  opened += 1;
  stand("in");
  return true;
}
