/** Keeps the session going. Page scripts never see a token: they travel in cookies. */

const KEY = "refreshed-at";
let onEnd = () => {};
export const whenSessionEnds = (then: () => void): void => {
  onEnd = then;
};

/**
 * One tab refreshes for all. The others wait for the lock, then find it was just done.
 * Returns false when there is no session to continue.
 */
export async function refresh(): Promise<boolean> {
  const asked = Date.now();
  const run = async () => {
    const last = Number(localStorage.getItem(KEY));
    if (last >= asked && last <= Date.now()) return true;
    const response = await fetch("/v1/auth/refresh", { method: "POST" });
    // Only a clear no ends the session. A server that is struggling does not.
    if (response.status === 401) onEnd();
    if (response.ok) localStorage.setItem(KEY, String(Date.now()));
    return response.ok;
  };
  try {
    return await (navigator.locks ? navigator.locks.request("refresh", run) : run());
  } catch {
    return false;
  }
}

/** Only our own pages, so a link cannot send someone elsewhere after they sign in. */
export const ownPage = (path: string | undefined): string =>
  path && /^\/(?![/\\])/.test(path) ? path : "/";
