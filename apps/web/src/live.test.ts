import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { type Change, Live } from "./live.ts";

class FakeSocket {
  static all: FakeSocket[] = [];
  readyState = 0;
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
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
  close() {
    this.readyState = 3;
    this.onclose?.();
  }
}

const handlers = () => ({ onChange: vi.fn<(c: Change) => void>(), onReload: vi.fn<() => void>() });
const make = () => new Live(() => new FakeSocket() as unknown as WebSocket);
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
  vi.advanceTimersByTime(120_000);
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
