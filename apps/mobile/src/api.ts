/** The API as this app calls it, and what it has loaded. */
import { ApiError, createApi } from "@stratum/api-client";
import { focusManager, onlineManager, QueryClient } from "@tanstack/react-query";
import { addNetworkStateListener } from "expo-network";
import { dismissAllNotificationsAsync, unregisterForNotificationsAsync } from "expo-notifications";
import { AppState } from "react-native";
import { dropDrafts } from "./drafts.ts";
import { SERVER } from "./server.ts";
import { accessToken, beforeOpening, endRest, leave, refresh } from "./session.ts";

export const api = createApi(refresh, SERVER, accessToken);

export const queries = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      // While a screen is open. Nothing is asked for while the phone is in a pocket
      refetchInterval: 30_000,
      retry: (tries, e) => !(e instanceof ApiError && e.status < 500) && tries < 2,
    },
  },
});

AppState.addEventListener("change", (now) => focusManager.setFocused(now === "active"));
onlineManager.setEventListener((set) => {
  const watched = addNetworkStateListener((now) => {
    set(now.isInternetReachable !== false);
    if (now.isInternetReachable) void endRest();
  });
  return () => watched.remove();
});

export async function signOut(): Promise<void> {
  // The server stops pushing when it hears of it. The phone stops showing them right away
  await unregisterForNotificationsAsync().catch(() => undefined);
  await leave();
}

/** What else must go when a session ends or another begins. */
export const alsoForget = new Set<() => void>();

/** When a session ends, however it ends, nothing it loaded stays behind. */
export function forgetAll(): void {
  for (const also of alsoForget) also();
  queries.clear();
  dropDrafts();
  void dismissAllNotificationsAsync();
}

beforeOpening(() => {
  for (const also of alsoForget) also();
  dropDrafts();
  void dismissAllNotificationsAsync();
  queries.removeQueries({ type: "inactive" });
  // What is on screen asks again, as the new session
  void queries.resetQueries();
});
