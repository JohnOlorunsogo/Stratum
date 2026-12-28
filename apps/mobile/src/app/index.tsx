/** The way in: signing in, or the organization that was open last. */
import { useQuery } from "@tanstack/react-query";
import { Redirect } from "expo-router";
import { useEffect, useState } from "react";
import { ScrollView, useWindowDimensions, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useAction } from "../action.ts";
import { signOut } from "../api.ts";
import { Core, hasScene, Mark, Scene } from "../art.tsx";
import { read } from "../keep.ts";
import { RADIUS, SPACE } from "../look.ts";
import { meQuery } from "../queries.ts";
import { signIn, useStanding } from "../session.ts";
import { Button, Empty, Problem, Room, Screen, Waiting, Words } from "../ui.tsx";

export default function Index() {
  return useStanding() === "in" ? <Home /> : <SignIn />;
}

function SignIn() {
  const { busy, problem, run } = useAction();
  const { height, fontScale } = useWindowDimensions();
  const tight = height < 680 || fontScale > 1.3;
  const artSize = tight ? Math.max(120, Math.round(180 / Math.max(1, fontScale * 0.85))) : 220;
  return (
    <Room>
      <SafeAreaView style={{ flex: 1 }}>
        <ScrollView
          contentContainerStyle={{
            flexGrow: 1,
            justifyContent: "space-between",
            padding: SPACE.section,
            gap: SPACE.wide,
          }}
        >
          <View
            style={{
              flex: 1,
              minHeight: artSize + SPACE.wide,
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {hasScene("door-core") ? (
              <View style={{ borderRadius: RADIUS.panel, overflow: "hidden" }}>
                <Scene name="door-core" width={artSize} height={Math.round((artSize * 5) / 4)} />
              </View>
            ) : (
              <Core size={artSize} settle />
            )}
          </View>
          <View style={{ gap: SPACE.wide }}>
            <View style={{ gap: SPACE.small }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.base }}>
                <Mark size={30} />
                {/* A name beside its mark: larger than this it does not fit on the line */}
                <Words size="title" strong accessibilityRole="header" maxFontSizeMultiplier={2}>
                  Stratum
                </Words>
              </View>
              <Words tone="ink2">Your work, your hours and what waits for your answer.</Words>
            </View>
            <Problem>{problem}</Problem>
            <Button kind="primary" disabled={busy} onPress={() => void run(signIn)}>
              Sign in
            </Button>
            <Words size="note" tone="ink3">
              Opens our sign-in page. This app never sees your password.
            </Words>
          </View>
        </ScrollView>
      </SafeAreaView>
    </Room>
  );
}

function Home() {
  const me = useQuery(meQuery);
  const [last, setLast] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    void read<string>("org").then(setLast);
  }, []);
  if (!me.data || last === undefined)
    return (
      <Screen>
        <Waiting what="your organizations" error={me.error} onAgain={() => void me.refetch()} />
        {me.error && <Button onPress={() => void signOut()}>Sign out</Button>}
      </Screen>
    );
  const orgs = me.data.organizations;
  const org = orgs.find((o) => o.id === last) ?? orgs[0];
  if (org) return <Redirect href={`/o/${org.id}` as "/"} />;
  return (
    <Screen onRefresh={() => me.refetch()}>
      <Empty title="No organization yet">
        Create one or accept an invitation on the web. Then pull down here to look again.
      </Empty>
      <Button onPress={() => void signOut()}>Sign out</Button>
    </Screen>
  );
}
