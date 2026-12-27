import createClient, { type Middleware } from "openapi-fetch";
import digits from "./currency-digits.json" with { type: "json" };
import type { paths } from "./schema.ts";

export type * from "./schema.ts";

/** How many digits the API keeps after the point, where that is not two. */
export const CURRENCY_DIGITS: Readonly<Record<string, number>> = digits;

/** An error in the API's one shape (RFC 9457). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly traceId: string | null;
  /** The record as it stands now, when a change was refused because it was out of date. */
  readonly current: { version: number } | null;

  constructor(status: number, body: Record<string, unknown>) {
    super(typeof body.title === "string" ? body.title : "Something went wrong");
    this.status = status;
    this.code = typeof body.code === "string" ? body.code : "unknown";
    this.traceId = typeof body.trace_id === "string" ? body.trace_id : null;
    this.current = (body.current as { version: number } | undefined) ?? null;
  }
}

const hex = (bytes: number) =>
  Array.from(crypto.getRandomValues(new Uint8Array(bytes)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");

/** Gets a new access token. False when the session is over. */
type Refresh = () => Promise<boolean>;

/**
 * An access token lasts 10 minutes, so a refusal usually means only that it ran out: get a new one
 * and send the same request again, once.
 */
function sendAgain(refresh: Refresh): (request: Request) => Promise<Response> {
  return async (request) => {
    const again = request.clone();
    const response = await fetch(request);
    if (response.status !== 401) return response;
    const body = (await response
      .clone()
      .json()
      .catch(() => ({}))) as Record<string, unknown>;
    // A wrong password is a 401 too, and has nothing to do with the token
    if (body.code !== "sign_in_required") return response;
    return (await refresh()) ? fetch(again) : response;
  };
}

const conventions: Middleware = {
  onRequest({ request }) {
    // Starts the trace that Core, the relay and Realtime continue
    request.headers.set("traceparent", `00-${hex(16)}-${hex(8)}-01`);
    return request;
  },
  async onResponse({ response }) {
    if (response.ok) return;
    const body = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    throw new ApiError(response.status, body);
  },
};

export function createApi(refresh: Refresh, baseUrl = "") {
  const client = createClient<paths>({ baseUrl, fetch: sendAgain(refresh) });
  client.use(conventions);
  return client;
}

/** Unwraps a reply. Errors have already been thrown as ApiError. */
export async function data<T>(reply: Promise<{ data?: T }>): Promise<T> {
  return (await reply).data as T;
}

export const newKey = (): string => crypto.randomUUID();
export const ifMatch = (version: number) => `"${version}"`;
