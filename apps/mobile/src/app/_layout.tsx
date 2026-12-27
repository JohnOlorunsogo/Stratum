import { AtkinsonHyperlegibleMono_400Regular } from "@expo-google-fonts/atkinson-hyperlegible-mono";
import {
  AtkinsonHyperlegibleNext_400Regular,
  AtkinsonHyperlegibleNext_600SemiBold,
} from "@expo-google-fonts/atkinson-hyperlegible-next";
import { QueryClientProvider } from "@tanstack/react-query";
import { useFonts } from "expo-font";
import { DarkTheme, DefaultTheme, Stack, ThemeProvider, useRouter } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect } from "react";
import { useColorScheme } from "react-native";
import { forgetAll, queries } from "../api.ts";
import { STRONG, useColors } from "../look.ts";
import { register, useTapped } from "../push.ts";
import { start, useOpened, useStanding } from "../session.ts";

void SplashScreen.preventAutoHideAsync();
void start();

export default function Root() {
  const colors = useColors();
  const dark = useColorScheme() === "dark";
  const router = useRouter();
  const standing = useStanding();
  const opened = useOpened();
  const [ready, failed] = useFonts({
    Atkinson: AtkinsonHyperlegibleNext_400Regular,
    "Atkinson-SemiBold": AtkinsonHyperlegibleNext_600SemiBold,
    AtkinsonMono: AtkinsonHyperlegibleMono_400Regular,
  });
  const loaded = (ready || failed !== null) && standing !== "unknown";
  useEffect(() => {
    if (loaded) void SplashScreen.hideAsync();
  }, [loaded]);
  // Again for each session: the server keeps the address with it
  useEffect(() => {
    if (standing === "in") void register();
    if (standing === "out") forgetAll();
  }, [standing, opened]);
  // With the tabs underneath, so there is a way back also when the push started the app
  const go = useCallback((to: string) => router.push(to as "/", { withAnchor: true }), [router]);
  useTapped(loaded && standing === "in", go);
  if (!loaded) return null;
  return (
    <QueryClientProvider client={queries}>
      <ThemeProvider value={dark ? DarkTheme : DefaultTheme}>
        <StatusBar style="auto" />
        <Stack
          screenOptions={{
            headerTintColor: colors.blueprint,
            headerTitleStyle: { fontFamily: STRONG, color: colors.graphite },
            headerStyle: { backgroundColor: colors.sheet },
            headerBackButtonDisplayMode: "minimal",
            contentStyle: { backgroundColor: colors.vellum },
          }}
        >
          <Stack.Screen name="index" options={{ headerShown: false }} />
          <Stack.Screen name="signed-in" options={{ headerShown: false }} />
          <Stack.Protected guard={standing === "in"}>
            <Stack.Screen name="o/[org]" options={{ headerShown: false }} />
          </Stack.Protected>
        </Stack>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
