/** Saving one change to a record that others change too. */
import { ApiError } from "@stratum/api-client";
import { clashes } from "./changed.ts";

/** Someone else changed the same field while it was being edited here. */
export class Clash<T> extends Error {
  readonly current: T;
  constructor(current: T) {
    super("Someone else changed this first");
    this.current = current;
  }
}

/** Save one change. `base` is the record as it was when the person began editing.
 * If someone else changed a different field meanwhile, both changes stand. If they changed the
 * same one, the person decides. */
export async function merge<T extends { version: number }, C extends object>(
  base: T,
  change: C,
  send: (version: number) => Promise<T>,
  onNewer: (current: T) => void = () => {},
): Promise<T> {
  let version = base.version;
  for (let tries = 0; ; tries++) {
    try {
      return await send(version);
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 412 || !e.current) throw e;
      const current = e.current as T;
      onNewer(current);
      if (clashes(base, current, change).length > 0 || tries >= 3) throw new Clash(current);
      version = current.version;
    }
  }
}
