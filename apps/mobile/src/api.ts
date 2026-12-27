/** The API as this app calls it, and what it has loaded. */
import { ApiError, createApi } from "@stratum/api-client";
import { focusManager, onlineManager, QueryClient } from "@tanstack/react-query";
import { addNetworkStateListener } from "expo-network";
import { dismissAllNotificationsAsync } from "expo-notifications";
import { AppState } from "react-native";
import { dropDrafts } from "./drafts.ts";
import { SERVER } from "./server.ts";
import { accessToken, end, refresh } from "./session.ts";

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
  const watched = addNetworkStateListener((now) => set(now.isInternetReachable !== false));
  return () => watched.remove();
});

export async function signOut(): Promise<void> {
  // The server forgets where to push together with the session. Without a connection the phone
  // still forgets it all, and the session can be ended from another device
  await api.POST("/v1/auth/sign-out").catch(() => undefined);
  await end();
}

/** When a session ends, however it ends, nothing it loaded stays behind. */
export function forgetAll(): void {
  queries.clear();
  dropDrafts();
  void dismissAllNotificationsAsync();
}
