/** The pictures of people that are on screen. A board can show the same few faces a thousand times,
 * so each is asked for once, together with the others that are asked for in the same moment. */
import type { PersonPicture } from "@stratum/api-client";

/** The most that one request may ask for. */
const TOGETHER = 50;
const FRESH = 5 * 60_000;
/** After it went wrong. */
const AGAIN = 30_000;

interface Known {
  picture: string | null;
  /** When it is worth asking again. */
  until: number;
}

export function keepPictures(load: (org: string, ids: string[]) => Promise<PersonPicture[]>) {
  const known = new Map<string, Known>();
  const wanted = new Map<string, Set<string>>();
  const listeners = new Set<() => void>();
  const key = (org: string, id: string) => `${org} ${id}`;
  const tell = () => {
    for (const listener of listeners) listener();
  };
  // What was asked before someone signed out must not arrive after
  let round = 0;

  async function ask(org: string, ids: string[], mine: number): Promise<void> {
    let found: PersonPicture[] | null = null;
    try {
      found = await load(org, ids);
    } catch {
      // Their initials stay
    }
    if (mine !== round) return;
    const until = Date.now() + (found ? FRESH : AGAIN);
    const byId = new Map(found?.map((p) => [p.user_id, p.picture]));
    for (const id of ids) {
      const before = known.get(key(org, id))?.picture ?? null;
      known.set(key(org, id), { picture: found ? (byId.get(id) ?? null) : before, until });
    }
    tell();
  }

  function askAll(): void {
    for (const [org, ids] of wanted) {
      const all = [...ids];
      for (let i = 0; i < all.length; i += TOGETHER) {
        void ask(org, all.slice(i, i + TOGETHER), round);
      }
    }
    wanted.clear();
  }

  return {
    subscribe(listener: () => void): () => void {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    /** A data address, or null: then their initials. */
    of: (org: string, id: string): string | null => known.get(key(org, id))?.picture ?? null,
    want(org: string, id: string): void {
      const now = known.get(key(org, id));
      if (now && now.until > Date.now()) return;
      // Not again while it is on its way
      known.set(key(org, id), { picture: now?.picture ?? null, until: Date.now() + AGAIN });
      if (wanted.size === 0) setTimeout(askAll, 0);
      const ids = wanted.get(org) ?? new Set();
      wanted.set(org, ids.add(id));
    },
    /** Someone changed their own: it shows everywhere at once. */
    changed(id: string, picture: string | null): void {
      for (const [at, now] of known) {
        if (at.endsWith(` ${id}`)) known.set(at, { ...now, picture });
      }
      tell();
    },
    forget(): void {
      round += 1;
      known.clear();
      wanted.clear();
      tell();
    },
  };
}
