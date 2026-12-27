import type { FileView, UploadView } from "@stratum/api-client";
import { expect, test } from "vitest";
import { Interrupted, sendAll, TRIES, type Wire } from "./sending.ts";

const MADE = { id: "made" } as FileView;
class Offline extends Error {}

/** A storage that keeps what it gets, and fails when told to. */
function storage(content: string, partSize: number, ahead = 3) {
  const count = Math.ceil(content.length / partSize);
  const kept = new Map<number, string>();
  let calls = 0;
  let fail: (call: number) => boolean = () => false;
  const sizeOf = (n: number) => (n < count ? partSize : content.length - (count - 1) * partSize);
  const view = (): UploadView => {
    const missing = Array.from({ length: count }, (_, i) => i + 1).filter((n) => !kept.has(n));
    return {
      id: "u",
      name: "a.txt",
      size: content.length,
      part_size: partSize,
      arrived: kept.size,
      parts: count,
      expires_at: "",
      links: missing
        .slice(0, ahead)
        .map((number) => ({ number, size: sizeOf(number), url: String(number) })),
    };
  };
  const rests: number[] = [];
  const wire: Wire = {
    look: async () => {
      if (fail(++calls)) throw new Offline();
      return view();
    },
    put: async (url, part, onSent) => {
      onSent(1);
      if (fail(++calls)) return calls % 2 ? 0 : 403;
      kept.set(Number(url), await part.text());
      return 200;
    },
    complete: async () => {
      if (fail(++calls)) throw new Offline();
      expect(kept.size).toBe(count);
      return MADE;
    },
    passes: (e) => e instanceof Offline,
    rest: async (tries) => void rests.push(tries),
  };
  return {
    wire,
    kept,
    rests,
    view,
    failing: (when: (call: number) => boolean) => {
      fail = when;
    },
    whole: () => [...kept].sort(([a], [b]) => a - b).map(([, text]) => text),
  };
}
const TEXT = "abcdefghijklmnopqrstuvwxyz";
const never = new AbortController().signal;

test("a file arrives whole, in parts, with links asked for as it goes", async () => {
  const s = storage(TEXT, 4);
  const sent: number[] = [];
  const made = await sendAll(new Blob([TEXT]), s.view(), s.wire, (b) => sent.push(b), never);
  expect(made).toBe(MADE);
  expect(s.whole().join("")).toBe(TEXT);
  expect(sent.at(-1)).toBe(TEXT.length);
  expect(Math.max(...sent)).toBeLessThanOrEqual(TEXT.length);
});

test("it goes on from what arrived, however often the connection breaks", async () => {
  for (const every of [3, 4, 5]) {
    const s = storage(TEXT, 3);
    s.failing((call) => call % every === 0);
    expect(await sendAll(new Blob([TEXT]), null, s.wire, () => {}, never)).toBe(MADE);
    expect(s.whole().join("")).toBe(TEXT);
  }
});

test("it stops when nothing arrives any more, and can be taken up again", async () => {
  const s = storage(TEXT, 5);
  s.failing((call) => call > 3);
  const stopped = sendAll(new Blob([TEXT]), s.view(), s.wire, () => {}, never);
  await expect(stopped).rejects.toBeInstanceOf(Interrupted);
  expect(s.rests).toHaveLength(TRIES - 1);
  expect(s.kept.size).toBeGreaterThan(0);
  s.failing(() => false);
  expect(await sendAll(new Blob([TEXT]), null, s.wire, () => {}, never)).toBe(MADE);
  expect(s.whole().join("")).toBe(TEXT);
});

test("a clear no ends it at once", async () => {
  const s = storage(TEXT, 5);
  s.wire.look = async () => {
    throw new Error("You cannot add files here");
  };
  await expect(sendAll(new Blob([TEXT]), null, s.wire, () => {}, never)).rejects.toThrow(
    "You cannot add files here",
  );
  expect(s.rests).toHaveLength(0);
});

test("cancelling stops it between parts", async () => {
  const s = storage(TEXT, 2);
  const stop = new AbortController();
  const sending = sendAll(new Blob([TEXT]), s.view(), s.wire, () => stop.abort(), stop.signal);
  await expect(sending).rejects.toThrow();
  expect(s.kept.size).toBeLessThan(TEXT.length / 2);
});
