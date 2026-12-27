/** Sends one file in parts, straight to the storage. Whatever breaks, it goes on from what arrived. */
import type { FileView, UploadView } from "@stratum/api-client";

export interface Wire {
  /** What is still missing, with fresh links. */
  look: () => Promise<UploadView>;
  /** Sends one part and returns the HTTP status, or 0 when nothing came back. */
  put: (
    url: string,
    part: Blob,
    onSent: (bytes: number) => void,
    signal: AbortSignal,
  ) => Promise<number>;
  complete: () => Promise<FileView>;
  /** Whether it is worth asking again after this went wrong. */
  passes: (e: unknown) => boolean;
  /** Until it makes sense to try again. */
  rest: (tries: number, signal: AbortSignal) => Promise<void>;
}

/** The connection stayed away for too long. What arrived is kept. */
export class Interrupted extends Error {}

const AT_ONCE = 4;
/** In a row, with nothing arriving in between. */
export const TRIES = 8;

export async function sendAll(
  file: Blob,
  first: UploadView | null,
  wire: Wire,
  onSent: (bytes: number) => void,
  signal: AbortSignal,
): Promise<FileView> {
  let view = first;
  let tries = 0;
  /** Runs it, and says null if it may work later. */
  const attempt = async <T>(what: () => Promise<T>): Promise<T | null> => {
    signal.throwIfAborted();
    try {
      return await what();
    } catch (e) {
      signal.throwIfAborted();
      if (!wire.passes(e)) throw e;
      return null;
    }
  };
  const failed = async () => {
    if (++tries >= TRIES) throw new Interrupted();
    await wire.rest(tries, signal);
  };
  for (;;) {
    view ??= await attempt(wire.look);
    if (!view) {
      await failed();
      continue;
    }
    if (view.links.length === 0) {
      const made = await attempt(wire.complete);
      if (made) return made;
      await failed();
      // It may have become a file, and only the answer got lost: completing twice is fine
      continue;
    }
    const arrived = await sendParts(file, view, wire, onSent, signal);
    signal.throwIfAborted();
    view = null;
    if (arrived > 0) tries = 0;
    else await failed();
  }
}

/** Every part of this view, a few at a time. Returns how many arrived. */
async function sendParts(
  file: Blob,
  view: UploadView,
  wire: Wire,
  onSent: (bytes: number) => void,
  signal: AbortSignal,
): Promise<number> {
  const left = [...view.links];
  const under = new Map<number, number>();
  const before = Math.min(view.size, view.arrived * view.part_size);
  const tell = () =>
    onSent(Math.min(view.size, before + [...under.values()].reduce((a, b) => a + b, 0)));
  let arrived = 0;
  let broken = false;
  const worker = async () => {
    for (let link = left.shift(); link && !broken; link = left.shift()) {
      const { number, size, url } = link;
      const from = (number - 1) * view.part_size;
      const status = await wire.put(
        url,
        file.slice(from, from + size),
        (bytes) => {
          under.set(number, bytes);
          tell();
        },
        signal,
      );
      if (status >= 200 && status < 300) {
        arrived++;
        under.set(number, size);
      } else {
        under.delete(number);
        // The others would fail too. Start again with fresh links
        broken = true;
      }
      tell();
    }
  };
  await Promise.all(Array.from({ length: AT_ONCE }, worker));
  return arrived;
}
