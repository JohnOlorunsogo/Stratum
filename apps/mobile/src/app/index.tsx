/** The way in: signing in, or the organization that was open last. */
import { useQuery } from "@tanstack/react-query";
import { Redirect } from "expo-router";
import { useEffect, useState } from "react";
import { View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useAction } from "../action.ts";
import { signOut } from "../api.ts";
import { read } from "../keep.ts";
import { SPACE, useColors } from "../look.ts";
import { meQuery } from "../queries.ts";
import { signIn, useStanding } from "../session.ts";
import { Button, Empty, Heading, Problem, Screen, Waiting, Words } from "../ui.tsx";

export default function Index() {
  return useStanding() === "in" ? <Home /> : <SignIn />;
}

function SignIn() {
  const colors = useColors();
  const { busy, problem, run } = useAction();
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.vellum }}>
      <View
        style={{ flex: 1, justifyContent: "flex-end", padding: SPACE.section, gap: SPACE.wide }}
      >
        {/* The title block of a drawing: what it is, and where to begin */}
        <View
          style={{
            borderTopWidth: 2,
            borderColor: colors.graphite,
            paddingTop: SPACE.wide,
            gap: SPACE.small,
          }}
        >
          <Heading size="title">Stratum</Heading>
          <Words tone="graphite2">Your work, your hours and what waits for your answer.</Words>
        </View>
        <Problem>{problem}</Problem>
        <Button kind="primary" disabled={busy} onPress={() => void run(signIn)}>
          Sign in
        </Button>
        <Words size="note" tone="graphite3">
          Opens our sign-in page. This app never sees your password.
        </Words>
      </View>
    </SafeAreaView>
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
