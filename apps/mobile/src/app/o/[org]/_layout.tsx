/** One organization. Whoever may not enter it now is told what is missing. */
import type { Organization } from "@stratum/api-client";
import { useQuery } from "@tanstack/react-query";
import { Redirect, Stack, useLocalSearchParams } from "expo-router";
import { openBrowserAsync } from "expo-web-browser";
import { useEffect } from "react";
import { View } from "react-native";
import { useAction } from "../../../action.ts";
import { queries, signOut } from "../../../api.ts";
import { Glyph } from "../../../art.tsx";
import { Here } from "../../../here.ts";
import { write } from "../../../keep.ts";
import { RADIUS, SPACE, STRONG, useColors } from "../../../look.ts";
import { meQuery } from "../../../queries.ts";
import { SERVER } from "../../../server.ts";
import { signIn } from "../../../session.ts";
import { Button, Heading, Problem, Screen, Sheet, Waiting, Words } from "../../../ui.tsx";

/** What lies underneath when a link or a push leads straight to another page. */
export const unstable_settings = { anchor: "(tabs)" };

export default function OrgLayout() {
  const colors = useColors();
  const { org } = useLocalSearchParams<{ org: string }>();
  const me = useQuery(meQuery);
  const here = me.data?.organizations.find((o) => o.id === org);
  useEffect(() => {
    if (here) void write("org", here.id);
  }, [here]);
  if (!me.data)
    return (
      <Screen>
        <Waiting what="your organization" error={me.error} onAgain={() => void me.refetch()} />
      </Screen>
    );
  // They left it, or a link led to one of someone else's
  if (!here) return <Redirect href="/" />;
  if (here.need) return <Missing org={here} />;
  return (
    <Here value={here.id}>
      <Stack
        screenOptions={{
          headerTintColor: colors.accent,
          headerTitleStyle: { fontFamily: STRONG, color: colors.ink },
          headerStyle: { backgroundColor: colors.paneSolid },
          headerBackButtonDisplayMode: "minimal",
          contentStyle: { backgroundColor: colors.canvas },
        }}
      >
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="task/[task]" options={{ title: "Task" }} />
        <Stack.Screen name="approvals" options={{ title: "Approvals" }} />
        <Stack.Screen name="sheet/[sheet]" options={{ title: "Week" }} />
        <Stack.Screen name="settings" options={{ title: "Notification settings" }} />
        <Stack.Screen name="portal/[project]" options={{ title: "Project" }} />
      </Stack>
    </Here>
  );
}

const NEEDS: Record<NonNullable<Organization["need"]>, string> = {
  sign_in_again: "It has been a while. This organization asks you to sign in again.",
  second_factor:
    "This organization asks for a second factor. Add one on the web, then sign in again.",
  single_sign_on:
    "This organization asks you to come in through its own sign-in. The next page leads there.",
  held: "Your access is on hold. Ask an administrator of the organization.",
  closing: "An owner closed this organization. Owners can take that back on the web.",
  suspended: "This organization is closed for now. We wrote to its owners about why.",
  locked: "This organization is closed at the moment. Ask one of its owners.",
};

function Missing({ org }: { org: Organization }) {
  const colors = useColors();
  const { busy, problem, run } = useAction();
  const { need } = org;
  return (
    <Screen onRefresh={() => queries.invalidateQueries()}>
      <Sheet padded>
        <View
          aria-hidden
          accessible={false}
          style={{
            width: 44,
            height: 44,
            borderRadius: RADIUS.card,
            backgroundColor: colors.accentWash,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <Glyph name="lock" size={24} color={colors.accent} plateColor={colors.accent} />
        </View>
        <Heading size="title">{org.name}</Heading>
        <Words tone="ink2">{need && NEEDS[need]}</Words>
        <Problem>{problem}</Problem>
        <View style={{ gap: SPACE.small }}>
          {need === "second_factor" && (
            <Button onPress={() => void openBrowserAsync(`${SERVER}/account`)}>
              Open my account
            </Button>
          )}
          {need && ["second_factor", "sign_in_again", "single_sign_on"].includes(need) && (
            <Button
              kind="primary"
              disabled={busy}
              onPress={() =>
                void run(async () => (await signIn()) && (await queries.invalidateQueries()))
              }
            >
              Sign in again
            </Button>
          )}
          <Button kind="quiet" onPress={() => void signOut()}>
            Sign out
          </Button>
        </View>
      </Sheet>
    </Screen>
  );
}
