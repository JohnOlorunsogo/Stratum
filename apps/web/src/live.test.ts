import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { type Change, Live } from "./live.ts";

class FakeSocket {
  static all: FakeSocket[] = [];
  readyState = 0;
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onclose: ((e: { code: number }) => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  constructor() {
    FakeSocket.all.push(this);
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  get(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  send(raw: string) {
    this.sent.push(JSON.parse(raw));
  }
  close(code = 1006) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

const handlers = () => ({
  onChange: vi.fn<(c: Change) => void>(),
  onReload: vi.fn<(upTo?: number) => void>(),
});
const make = (refresh = async () => true) =>
  new Live(() => new FakeSocket() as unknown as WebSocket, refresh);
const latest = () => FakeSocket.all.at(-1) as FakeSocket;
const change = (seq: number) => ({ op: "change", project: "p", seq });

beforeEach(() => {
  FakeSocket.all = [];
  vi.useFakeTimers();
});
afterEach(() => vi.useRealTimers());

test("passes on changes in order and ignores repeats", () => {
  const h = handlers();
  make().listen("o", "p", h);
  latest().open();
  expect(latest().sent).toEqual([{ op: "listen", org: "o", project: "p" }]);
  latest().get({ op: "listening", project: "p", seq: 4 });
  expect(h.onReload).toHaveBeenCalledTimes(1);
  for (const seq of [5, 5, 4, 6]) latest().get(change(seq));
  expect(h.onChange.mock.calls.map(([c]) => c.seq)).toEqual([5, 6]);
  expect(h.onReload).toHaveBeenCalledTimes(1);
});

test("says how far it got, so only what is behind loads again", () => {
  const h = handlers();
  make().listen("o", "p", h);
  latest().open();
  latest().get({ op: "listening", project: "p", seq: 4 });
  latest().get(change(7));
  latest().get({ op: "reload" });
  expect(h.onReload.mock.calls).toEqual([[4], [7], []]);
});

test("changes to someone's own work have no common count", () => {
  const h = handlers();
  make().listen("o", "mine", h);
  latest().open();
  latest().get({ op: "listening", project: "mine", seq: 0 });
  for (const seq of [7, 3, 3]) latest().get({ op: "change", project: "mine", seq });
  expect(h.onChange).toHaveBeenCalledTimes(3);
  expect(h.onReload).toHaveBeenCalledTimes(1);
});

test("one that joins others has missed what came before it", async () => {
  const [first, second, gone] = [handlers(), handlers(), handlers()];
  const l = make();
  l.listen("o", "p", first);
  l.listen("o", "mine", first);
  latest().open();
  latest().get({ op: "listening", project: "p", seq: 4 });
  latest().get({ op: "listening", project: "mine", seq: 0 });
  latest().get(change(5));
  l.listen("o", "p", second);
  l.listen("o", "mine", second);
  l.listen("o", "p", gone)();
  await Promise.resolve();
  expect(second.onReload.mock.calls).toEqual([[5], [undefined]]);
  expect(first.onReload).toHaveBeenCalledTimes(2);
  expect(gone.onReload).not.toHaveBeenCalled();
  latest().get(change(6));
  expect(second.onChange).toHaveBeenCalledTimes(1);
});

test("a gap in the numbers loads everything again, then carries on", () => {
  const h = handlers();
  make().listen("o", "p", h);
  latest().open();
  latest().get({ op: "listening", project: "p", seq: 1 });
  latest().get(change(3));
  expect(h.onChange).not.toHaveBeenCalled();
  expect(h.onReload).toHaveBeenCalledTimes(2);
  latest().get(change(4));
  expect(h.onChange).toHaveBeenCalledTimes(1);
});

test("polls every 30 seconds while down, and stops once live again", () => {
  const h = handlers();
  const l = make();
  l.listen("o", "p", h);
  latest().close();
  expect(l.state).toBe("polling");
  // Reconnects keep failing for a minute
  for (let i = 0; i < 60; i++) {
    vi.advanceTimersByTime(1_000);
    if (latest().readyState === 0) latest().close();
  }
  expect(h.onReload).toHaveBeenCalledTimes(2);
  while (latest().readyState !== 0) vi.advanceTimersByTime(1_000);
  latest().open();
  latest().get({ op: "listening", project: "p", seq: 9 });
  expect(l.state).toBe("live");
  const before = h.onReload.mock.calls.length;
  for (let i = 0; i < 5; i++) {
    vi.advanceTimersByTime(25_000);
    latest().get({ op: "beat" });
  }
  expect(h.onReload).toHaveBeenCalledTimes(before);
});

test("closes when nothing is listening, and does not come back", () => {
  const stop = make().listen("o", "p", handlers());
  latest().open();
  stop();
  expect(latest().readyState).toBe(3);
  vi.advanceTimersByTime(120_000);
  expect(FakeSocket.all).toHaveLength(1);
});

test("a token that ran out is renewed at once, and only once", async () => {
  const refresh = vi.fn(async () => true);
  const live = make(refresh);
  live.listen("o", "p", handlers());
  latest().open();
  latest().get({ op: "listening", project: "p", seq: 1 });
  latest().close(4401);
  await vi.advanceTimersByTimeAsync(0);
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(FakeSocket.all).toHaveLength(2);
  expect(live.state).toBe("live");
  // Refused again although the token is new: wait like after any other failure
  latest().close(4401);
  await vi.advanceTimersByTimeAsync(0);
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(FakeSocket.all).toHaveLength(2);
  expect(live.state).toBe("polling");
});

test("a session that ended does not come back at once", async () => {
  const live = make(async () => false);
  live.listen("o", "p", handlers());
  latest().open();
  latest().close(4401);
  await vi.advanceTimersByTimeAsync(0);
  expect(FakeSocket.all).toHaveLength(1);
  expect(live.state).toBe("polling");
});

test("a connection that falls silent is given up, though nothing closed it", async () => {
  const h = handlers();
  const l = make();
  l.listen("o", "p", h);
  const first = latest();
  first.open();
  first.get({ op: "listening", project: "p", seq: 4 });
  for (let i = 0; i < 6; i++) {
    await vi.advanceTimersByTimeAsync(25_000);
    first.get({ op: "beat" });
  }
  expect(l.state).toBe("live");
  expect(h.onReload).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(60_000);
  expect(l.state).toBe("polling");
  await vi.advanceTimersByTimeAsync(1_000);
  expect(FakeSocket.all).toHaveLength(2);
  latest().open();
  latest().get({ op: "listening", project: "p", seq: 9 });
  expect(l.state).toBe("live");
  // Whatever the old one still says is not heard
  first.get(change(10));
  expect(h.onChange).not.toHaveBeenCalled();
});
