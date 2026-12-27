import { randomUUID } from "node:crypto";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { Redis } from "iovalkey";
import { afterAll, afterEach, beforeAll, expect, test, vi } from "vitest";
import WebSocket from "ws";
import type { Config } from "../src/config.ts";
import { mayListen } from "../src/core.ts";
import type { ServerMessage } from "../src/protocol.ts";
import { type Running, start } from "../src/server.ts";

const valkeyUrl = "redis://127.0.0.1:56380/2";
const origin = "http://app.test";
const org = randomUUID();
let core: Server;
let bus: Redis;
let config: Config;
/** What the stand-in for Core answers. `before` runs once, when first asked about `project`: a
 * screen of the test before may still be asking about its own. */
let answer: {
  status: number;
  seq: number;
  project?: string;
  before?: (() => Promise<unknown>) | undefined;
};
const who = { user_id: randomUUID(), session_id: randomUUID() };
const asked: Record<string, string>[] = [];
/** How long Core takes, how many it has before it, and the most it ever had. */
let slow = 0;
let busy = 0;
let most = 0;
const nodes: Running[] = [];
const screens: WebSocket[] = [];

beforeAll(async () => {
  core = createServer(async (request, response) => {
    let body = "";
    for await (const part of request) body += part;
    const question = JSON.parse(body) as Record<string, string>;
    asked.push(question);
    busy += 1;
    most = Math.max(most, busy);
    if (slow) await new Promise((r) => setTimeout(r, slow));
    busy -= 1;
    const { before, project } = answer;
    if (before && question.project_id === project) {
      answer.before = undefined;
      await before();
    }
    response.writeHead(answer.status, { "content-type": "application/json" });
    response.end(JSON.stringify({ seq: answer.seq, ...who }));
  });
  await new Promise<void>((r) => core.listen(0, "127.0.0.1", r));
  bus = new Redis(valkeyUrl);
  config = {
    host: "127.0.0.1",
    port: 0,
    valkeyUrl,
    coreUrl: `http://127.0.0.1:${(core.address() as AddressInfo).port}`,
    coreSecret: "s",
    origins: [origin],
    cookie: "access",
    recheckMs: 100,
    unusedMs: 60_000,
    unconfirmedMs: 300,
    otlpEndpoint: null,
  };
});
afterEach(async () => {
  for (const s of screens.splice(0)) s.terminate();
  await Promise.all(nodes.splice(0).map((n) => n.close()));
});
afterAll(() => {
  bus.disconnect();
  core.close();
});

async function node(more: Partial<Config> = {}): Promise<Running> {
  const n = await start({ ...config, ...more });
  nodes.push(n);
  return n;
}

async function screen(n: Running, headers: Record<string, string> = {}) {
  const ws = new WebSocket(`ws://127.0.0.1:${n.port}/v1/realtime`, {
    headers: { origin, cookie: "access=abc", ...headers },
  });
  screens.push(ws);
  const got: ServerMessage[] = [];
  let closed: number | null = null;
  let beats = 0;
  ws.on("message", (raw) => {
    const message = JSON.parse(String(raw)) as ServerMessage;
    if (message.op === "beat") beats += 1;
    else got.push(message);
  });
  ws.on("close", (code) => {
    closed = code;
  });
  await new Promise<void>((resolve, reject) => ws.once("open", resolve).once("error", reject));
  return {
    got,
    beats: () => beats,
    closed: () => closed,
    listen: (project: string) => ws.send(JSON.stringify({ op: "listen", org, project })),
    send: (raw: string) => ws.send(raw),
  };
}

const change = (seq: number) => ({
  seq,
  type: "work.task.changed",
  subject: randomUUID(),
  actor: null,
  version: 1,
  changed: ["title"],
  traceparent: null,
});
const publish = (project: string, seq: number) =>
  bus.publish(`events:${org}:${project}`, JSON.stringify(change(seq)));
const seqs = (got: ServerMessage[]) => got.flatMap((m) => (m.op === "change" ? [m.seq] : []));

test("screens on different nodes both hear a change", async () => {
  answer = { status: 200, seq: 4 };
  const project = randomUUID();
  const [a, b] = [await screen(await node()), await screen(await node())];
  for (const s of [a, b]) {
    s.listen(project);
    await vi.waitFor(() => expect(s.got).toEqual([{ op: "listening", project, seq: 4 }]));
  }
  await publish(project, 5);
  for (const s of [a, b]) await vi.waitFor(() => expect(seqs(s.got)).toEqual([5]));
});

test("a change that lands while access is being checked is not lost or repeated", async () => {
  const project = randomUUID();
  answer = {
    status: 200,
    seq: 7,
    project,
    before: async () => {
      await publish(project, 7);
      await publish(project, 8);
      await new Promise((r) => setTimeout(r, 30));
    },
  };
  const s = await screen(await node());
  s.listen(project);
  await vi.waitFor(() => expect(seqs(s.got)).toEqual([8]));
  expect(s.got[0]).toEqual({ op: "listening", project, seq: 7 });
});

test("a person hears of their own work in any project, and only theirs", async () => {
  answer = { status: 200, seq: 0 };
  asked.length = 0;
  const n = await node();
  const s = await screen(n);
  s.listen("mine");
  await vi.waitFor(() => expect(s.got).toEqual([{ op: "listening", project: "mine", seq: 0 }]));
  expect(asked).toContainEqual(expect.objectContaining({ org_id: org, project_id: null }));
  const tell = (person: string, seq: number) =>
    bus.publish(`mine:${org}:${person}`, JSON.stringify(change(seq)));
  await tell(randomUUID(), 1);
  // Counted by project, so a lower number can follow a higher one
  await tell(who.user_id, 9);
  await tell(who.user_id, 2);
  await vi.waitFor(() => expect(seqs(s.got)).toEqual([9, 2]));
  answer = { status: 404, seq: 0 };
  await vi.waitFor(() => expect(s.got.at(-1)).toEqual({ op: "refused", project: "mine" }));
  expect(n.feed.channels).toBe(0);
});

test("without access nothing is heard", async () => {
  answer = { status: 404, seq: 0 };
  const project = randomUUID();
  const n = await node();
  const s = await screen(n);
  s.listen(project);
  await vi.waitFor(() => expect(s.got).toEqual([{ op: "refused", project }]));
  expect(n.feed.channels).toBe(0);
  await publish(project, 1);
  await new Promise((r) => setTimeout(r, 50));
  expect(s.got).toHaveLength(1);
});

test("an open screen stops hearing once access ends", async () => {
  answer = { status: 200, seq: 0 };
  const project = randomUUID();
  const s = await screen(await node());
  s.listen(project);
  await vi.waitFor(() => expect(s.got).toHaveLength(1));
  answer = { status: 404, seq: 0 };
  await vi.waitFor(() => expect(s.got.at(-1)).toEqual({ op: "refused", project }));
  await publish(project, 1);
  await new Promise((r) => setTimeout(r, 50));
  expect(seqs(s.got)).toEqual([]);
});

test("a screen names its session once the cookie has served", async () => {
  answer = { status: 200, seq: 0 };
  asked.length = 0;
  const s = await screen(await node());
  s.listen(randomUUID());
  await vi.waitFor(() => expect(asked.length).toBeGreaterThan(2));
  expect(asked[0]).toMatchObject({ access: "abc" });
  expect(asked[1]).toMatchObject({ session_id: who.session_id });
  expect(asked[1]).not.toHaveProperty("access");
});

test.each([
  ["session", () => who.session_id, 401],
  ["person", () => who.user_id, 404],
  ["organization", () => org, 404],
  ["project", (project: string) => project, 404],
])("news about its %s makes a screen check at once", async (_, subject, status) => {
  answer = { status: 200, seq: 0 };
  // Far apart, so only the news can be what triggers the check
  const n = await start({ ...config, recheckMs: 60_000 });
  nodes.push(n);
  const project = randomUUID();
  const s = await screen(n);
  s.listen(project);
  await vi.waitFor(() => expect(s.got).toHaveLength(1));
  answer = { status, seq: 0 };
  await bus.publish("access", JSON.stringify({ subject: randomUUID() }));
  await new Promise((r) => setTimeout(r, 50));
  expect(s.got).toHaveLength(1);
  await bus.publish("access", JSON.stringify({ subject: subject(project) }));
  if (status === 401) await vi.waitFor(() => expect(s.closed()).toBe(4401));
  else await vi.waitFor(() => expect(s.got.at(-1)).toEqual({ op: "refused", project }));
  await publish(project, 1);
  await new Promise((r) => setTimeout(r, 50));
  expect(seqs(s.got)).toEqual([]);
});

test("when Core cannot confirm access the screen is closed in time", async () => {
  answer = { status: 200, seq: 0 };
  const s = await screen(await node());
  s.listen(randomUUID());
  await vi.waitFor(() => expect(s.got).toHaveLength(1));
  answer = { status: 503, seq: 0 };
  await new Promise((r) => setTimeout(r, 150));
  expect(s.closed()).toBeNull();
  await vi.waitFor(() => expect(s.closed()).toBe(1013));
});

test("other origins, missing sessions and unreadable messages are refused", async () => {
  const n = await node();
  await expect(screen(n, { origin: "https://evil.example" })).rejects.toThrow("403");
  const nobody = await screen(n, { cookie: "" });
  await vi.waitFor(() => expect(nobody.closed()).toBe(4401));
  const s = await screen(n);
  s.send('{"op":"listen","org":"*","project":"*"}');
  await vi.waitFor(() => expect(s.closed()).toBe(1008));
});

test("screens are told to reload after the feed connection drops", async () => {
  answer = { status: 200, seq: 0 };
  const project = randomUUID();
  const s = await screen(await node());
  s.listen(project);
  await vi.waitFor(() => expect(s.got).toHaveLength(1));
  await bus.call("CLIENT", "KILL", "TYPE", "pubsub");
  await vi.waitFor(() => expect(s.got.at(-1)).toEqual({ op: "reload" }), 3_000);
  await vi.waitFor(async () => {
    await publish(project, 1);
    expect(seqs(s.got)).toContain(1);
  });
});

test("a connection that never gets in is not kept", async () => {
  answer = { status: 200, seq: 0 };
  const idle = await screen(await node({ unusedMs: 100 }));
  await vi.waitFor(() => expect(idle.closed()).toBe(1008));
});

test("a flood of messages ends the connection", async () => {
  answer = { status: 200, seq: 0 };
  const s = await screen(await node());
  const stop = JSON.stringify({ op: "stop", org, project: randomUUID() });
  for (let i = 0; i < 400; i++) s.send(stop);
  await vi.waitFor(() => expect(s.closed()).toBe(1008));
});

test("a screen hears a beat while nothing happens, and measurements say how many there are", async () => {
  const n = await node();
  const s = await screen(n);
  await vi.waitFor(() => expect(s.beats()).toBeGreaterThan(1));
  const said = await (await fetch(`http://127.0.0.1:${n.port}/metrics`)).text();
  expect(said).toContain("stratum_screens 1\n");
  expect(said).toContain("stratum_feed_connected 1\n");
});

test("a burst of news does not become a burst of questions", async () => {
  answer = { status: 200, seq: 0 };
  const n = await start({ ...config, recheckMs: 60_000 });
  nodes.push(n);
  const project = randomUUID();
  const all = await Promise.all(Array.from({ length: 30 }, () => screen(n)));
  for (const s of all) s.listen(project);
  await vi.waitFor(() => expect(all.every((s) => s.got.length === 1)).toBe(true));
  asked.length = 0;
  most = 0;
  slow = 20;
  try {
    for (let i = 0; i < 20; i++) await bus.publish("access", JSON.stringify({ subject: project }));
    await vi.waitFor(() => expect(asked.length).toBeGreaterThanOrEqual(10));
    // The last of the news counts: whoever lost access while others were asked is told
    answer = { status: 404, seq: 0 };
    await bus.publish("access", JSON.stringify({ subject: project }));
    await vi.waitFor(() => expect(all.every((s) => s.got.at(-1)?.op === "refused")).toBe(true));
    expect(most).toBeLessThanOrEqual(10);
    // All 30 are the same session, so one unsent question serves them all: not 630
    expect(asked.length).toBeLessThan(60);
  } finally {
    slow = 0;
  }
});

test("a screen hears nothing more when its access was confirmed too long ago", async () => {
  const project = randomUUID();
  answer = { status: 200, seq: 0 };
  const s = await screen(await node());
  s.listen(project);
  await vi.waitFor(() => expect(s.got.length).toBe(1));
  // Core hangs, so nobody can say whether they still may
  slow = 1_500;
  try {
    await new Promise((r) => setTimeout(r, 600));
    await publish(project, 1);
    await vi.waitFor(() => expect(s.closed()).toBe(1013));
    expect(seqs(s.got)).toEqual([]);
  } finally {
    slow = 0;
  }
});

test("one session cannot make all others wait", async () => {
  answer = { status: 200, seq: 0 };
  slow = 50;
  try {
    const mine = { session_id: randomUUID() };
    const greedy = Array.from({ length: 300 }, () => mayListen(config, mine, org, randomUUID()));
    const began = Date.now();
    const other = await mayListen(config, { session_id: randomUUID() }, org, randomUUID());
    expect(other.ok).toBe(true);
    // Behind 100 questions, ten at once, and not behind 300
    expect(Date.now() - began).toBeLessThan(1_100);
    const said = await Promise.all(greedy);
    // Ten at once and 100 that wait, less what the test before still held
    const answered = said.filter((a) => a.ok === true).length;
    expect(answered).toBeGreaterThanOrEqual(100);
    expect(answered).toBeLessThanOrEqual(110);
  } finally {
    slow = 0;
  }
});
