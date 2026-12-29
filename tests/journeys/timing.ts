import { expect } from "@playwright/test";

const ROUNDS = 3;

/** Something else on the machine can slow a round, so one within the limit is enough. A slow app
 * slows them all. `round` returns the slowest time that counts, in milliseconds. */
export async function inTime(what: string, limit: number, round: () => Promise<number>) {
  for (let n = 1; ; n++) {
    const slowest = await round();
    if (slowest < limit || n === ROUNDS) return expect(slowest, what).toBeLessThan(limit);
    console.log(`${what}: round ${n} took ${slowest.toFixed(0)} ms, so it is timed again`);
  }
}
