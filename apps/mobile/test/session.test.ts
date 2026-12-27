import { createHash } from "node:crypto";
import { openAuthSessionAsync } from "expo-web-browser";
import { read, write } from "../src/keep.ts";
import * as session from "../src/session.ts";

interface Sent {
  path: string;
  body: Record<string, string>;
}
let sent: Sent[] = [];
let answers: (() => Response | Promise<Response>)[] = [];
const reply =
  (status: number, body: object = {}) =>
  () =>
    new Response(JSON.stringify(body), { status });
const tokens = (n: number, expires_in = 600) =>
  reply(200, { access: `a${n}`, refresh: `r${n}`, expires_in, device: "d" });

beforeEach(async () => {
  sent = [];
  answers = [];
  await session.end();
  globalThis.fetch = jest.fn(async (url: string, init: { body?: string }) => {
    sent.push({ path: url.split("/v1/auth/")[1] ?? "", body: JSON.parse(init.body ?? "{}") });
    const answer = answers.shift();
    if (!answer) throw new Error("no connection");
    return answer();
  }) as unknown as typeof fetch;
});

/** Someone goes through the page, which leads back with a code. */
async function signIn(
  back = (asked: URLSearchParams) => `stratum://signed-in?code=c&state=${asked.get("state")}`,
) {
  let asked = new URLSearchParams();
  jest.mocked(openAuthSessionAsync).mockImplementation(async (page) => {
    asked = new URLSearchParams(page.split("?")[1]);
    return { type: "success", url: back(asked) } as Awaited<
      ReturnType<typeof openAuthSessionAsync>
    >;
  });
  const done = await session.signIn();
  return { done, asked };
}

test("only this app can use the code that comes back", async () => {
  answers = [tokens(1)];
  const { done, asked } = await signIn();
  expect(done).toBe(true);
  const [{ path, body }] = sent as [Sent];
  expect(path).toBe("phone-sessions");
  expect(
    createHash("sha256")
      .update(body.verifier ?? "")
      .digest("base64url"),
  ).toBe(asked.get("challenge"));
  expect(await session.accessToken()).toBe("a1");
  // Used up, so the same link does nothing again
  expect(await read("pending")).toBeNull();
});

test("an answer to a question this app did not ask signs nobody in", async () => {
  const { done } = await signIn(() => "stratum://signed-in?code=c&state=another");
  expect(done).toBe(false);
  expect(sent).toEqual([]);
  expect(await session.accessToken()).toBeNull();
});

test("those who ask at once share one refresh", async () => {
  answers = [tokens(1, 0), tokens(2)];
  await signIn();
  const all = await Promise.all([1, 2, 3].map(() => session.accessToken()));
  expect(all).toEqual(["a2", "a2", "a2"]);
  expect(sent.map((s) => s.path)).toEqual(["phone-sessions", "phone-sessions/refresh"]);
});

test("a lost reply is asked for again by the same name", async () => {
  answers = [tokens(1, 0)];
  await signIn();
  expect(await session.refresh()).toBe(false);
  expect(await read("session")).toMatchObject({ refresh: "r1" });
  answers = [tokens(2), tokens(3)];
  expect(await session.refresh()).toBe(true);
  expect(await session.refresh()).toBe(true);
  const [, lost, again, next] = sent as [Sent, Sent, Sent, Sent];
  expect(again.body).toEqual(lost.body);
  expect(next.body.refresh).toBe("r2");
  expect(next.body.attempt).not.toBe(again.body.attempt);
});

test("a server in trouble does not sign anyone out, and a refusal does", async () => {
  await write("session", { refresh: "r1", attempt: null });
  answers = [reply(503), reply(401)];
  expect(await session.refresh()).toBe(false);
  expect(await read("session")).toMatchObject({ refresh: "r1" });
  expect(await session.refresh()).toBe(false);
  expect(await read("session")).toBeNull();
});

test("signing in again closes the session it replaces", async () => {
  answers = [tokens(1), tokens(2), reply(204)];
  await signIn();
  await signIn();
  expect(sent.map((s) => s.path)).toEqual(["phone-sessions", "phone-sessions", "sign-out"]);
  expect(await session.accessToken()).toBe("a2");
});
