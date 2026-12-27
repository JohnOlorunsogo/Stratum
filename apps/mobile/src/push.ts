/** Pushes: telling the server where this phone is, and going where a push leads. */
import { data } from "@stratum/api-client";
import * as Application from "expo-application";
import * as Notifications from "expo-notifications";
import { openBrowserAsync } from "expo-web-browser";
import { useCallback, useEffect, useState } from "react";
import { AppState, Platform } from "react-native";
import { api } from "./api.ts";
import { SERVER } from "./server.ts";
import { whereTo } from "./where.ts";

// Also while the app is open: what is on screen may be about something else
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

async function tell(token: string): Promise<void> {
  const sandbox =
    Platform.OS === "ios" &&
    (await Application.getIosPushNotificationServiceEnvironmentAsync()) !== "production";
  await data(
    api.PUT("/v1/me/push-address", {
      body: { platform: Platform.OS === "ios" ? "ios" : "android", token, sandbox },
    }),
  );
}

/** Addresses change now and then, so each start says it again. Without one the app still works. */
export async function register(): Promise<void> {
  try {
    if (!(await Notifications.getPermissionsAsync()).granted) return;
    if (Platform.OS === "android") {
      await Notifications.setNotificationChannelAsync("notices", {
        name: "Notifications",
        importance: Notifications.AndroidImportance.DEFAULT,
      });
    }
    await tell((await Notifications.getDevicePushTokenAsync()).data as string);
  } catch (e) {
    console.info("This phone gets no pushes:", e instanceof Error ? e.message : e);
  }
}

export type Allowed = "yes" | "not_asked" | "no";

/** Whether this phone shows them, also after a visit to its settings. */
export function useAllowed(): [Allowed | null, () => Promise<void>] {
  const [allowed, setAllowed] = useState<Allowed | null>(null);
  const look = useCallback(async () => {
    const now = await Notifications.getPermissionsAsync();
    setAllowed(now.granted ? "yes" : now.canAskAgain ? "not_asked" : "no");
  }, []);
  useEffect(() => {
    void look();
    const watched = AppState.addEventListener("change", (s) => s === "active" && void look());
    return () => watched.remove();
  }, [look]);
  const ask = async () => {
    await Notifications.requestPermissionsAsync();
    await look();
    await register();
  };
  return [allowed, ask];
}

/** The two services put our part of a push in different places. */
export function pathOf(response: Notifications.NotificationResponse): string | null {
  const { content, trigger } = response.notification.request;
  const payload = (trigger as { payload?: Record<string, unknown> } | null)?.payload;
  const path = content.data?.path ?? payload?.path;
  return typeof path === "string" && path.startsWith("/o/") ? path : null;
}

/** Follows a push that was tapped, also the one that started the app. */
export function useTapped(ready: boolean, go: (to: string) => void): void {
  const tapped = Notifications.useLastNotificationResponse();
  const path = ready && tapped ? pathOf(tapped) : null;
  useEffect(() => {
    if (!path) return;
    Notifications.clearLastNotificationResponse();
    const here = whereTo(path);
    // Files, budgets and the like are only on the web
    if (here) go(here);
    else void openBrowserAsync(SERVER + path);
  }, [path, go]);
}
