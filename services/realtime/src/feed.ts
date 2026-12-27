import { Redis } from "iovalkey";
import type { Change } from "./protocol.ts";

const ACCESS = "access";
type Listener = (change: Change) => void;

export const ofProject = (org: string, project: string) => `events:${org}:${project}`;
export const ofPerson = (org: string, person: string) => `mine:${org}:${person}`;

/** One shared connection to the cache. A node hears only the channels its screens are on. */
export class Feed {
  readonly #redis: Redis;
  readonly #listeners = new Map<string, Set<Listener>>();
  #connectedBefore = false;

  /**
   * `onGap` runs after a lost connection returns, because messages may have been missed.
   * `onAccess` names a session, person, project or organization whose access may have just ended.
   */
  constructor(url: string, onGap: () => void, onAccess: (subject: string) => void) {
    this.#redis = new Redis(url, {
      maxRetriesPerRequest: null,
      retryStrategy: (n) => Math.min(100 * 2 ** n, 5_000),
    });
    this.#redis.on("error", (e: Error) =>
      console.error(
        JSON.stringify({ level: "error", message: "feed connection", error: e.message }),
      ),
    );
    this.#redis.on("ready", () => {
      if (this.#connectedBefore) onGap();
      this.#connectedBefore = true;
    });
    this.#redis.subscribe(ACCESS).catch(() => {});
    this.#redis.on("message", (channel: string, raw: string) => {
      if (channel === ACCESS) return onAccess((JSON.parse(raw) as { subject: string }).subject);
      const change = JSON.parse(raw) as Change;
      for (const listener of this.#listeners.get(channel) ?? []) listener(change);
    });
  }

  async add(channel: string, listener: Listener): Promise<void> {
    const existing = this.#listeners.get(channel);
    if (existing) existing.add(listener);
    else this.#listeners.set(channel, new Set([listener]));
    // Always wait for the subscription: a second listener may arrive while the first is pending
    await this.#redis.subscribe(channel);
  }

  remove(channel: string, listener: Listener): void {
    const set = this.#listeners.get(channel);
    set?.delete(listener);
    if (set?.size === 0) {
      this.#listeners.delete(channel);
      this.#redis.unsubscribe(channel).catch(() => {});
    }
  }

  get connected(): boolean {
    return this.#redis.status === "ready";
  }

  get channels(): number {
    return this.#listeners.size;
  }

  close(): void {
    this.#redis.disconnect();
  }
}
