import { useQuery } from "@tanstack/react-query";
import Constants from "expo-constants";
import { useRouter } from "expo-router";
import { openBrowserAsync } from "expo-web-browser";
import { Alert, View } from "react-native";
import { signOut } from "../../../../api.ts";
import { Face } from "../../../../art.tsx";
import { useHere } from "../../../../here.ts";
import { SPACE } from "../../../../look.ts";
import { meQuery, sheetsQuery, useOrg } from "../../../../queries.ts";
import { SERVER } from "../../../../server.ts";
import { Line, Note, Screen, Section, Sheet, Words } from "../../../../ui.tsx";

export default function More() {
  const org = useHere();
  const router = useRouter();
  const { data: me } = useQuery(meQuery);
  const here = useOrg(org);
  const staff = here?.role !== "guest";
  const { data: sheets } = useQuery({ ...sheetsQuery(org), enabled: staff });
  const waiting = sheets?.filter((s) => s.may_decide).length ?? 0;
  const leave = () =>
    Alert.alert("Sign out?", "This phone gets no more notifications until you sign in again.", [
      { text: "Cancel", style: "cancel" },
      { text: "Sign out", style: "destructive", onPress: () => void signOut() },
    ]);
  return (
    <Screen>
      <Sheet>
        {staff && (
          <Line
            first
            glyph="approvals"
            opens
            onPress={() => router.push(`/o/${org}/approvals` as "/")}
          >
            <Words>Approvals</Words>
            <Note>{waiting === 0 ? "Nothing waits for you" : `${waiting} waiting for you`}</Note>
          </Line>
        )}
        <Line
          first={!staff}
          glyph="notifications"
          opens
          onPress={() => router.push(`/o/${org}/settings` as "/")}
        >
          <Words>Notification settings</Words>
        </Line>
        <Line glyph="external" opens onPress={() => void openBrowserAsync(`${SERVER}/o/${org}`)}>
          <Words>Open Stratum on the web</Words>
          <Note>Boards, plans, files and budgets are there</Note>
        </Line>
      </Sheet>
      <Section title="Organizations">
        <Sheet>
          {me?.organizations.map((o, i) => (
            <Line
              key={o.id}
              first={i === 0}
              accessibilityRole="radio"
              accessibilityState={{ checked: o.id === org }}
              onPress={() => o.id !== org && router.replace(`/o/${o.id}` as "/")}
            >
              <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.base }}>
                <Face name={o.name} size={26} />
                <View style={{ flex: 1, gap: 2 }}>
                  <Words strong={o.id === org}>{o.name}</Words>
                  {o.id === org && <Note>Open now</Note>}
                </View>
              </View>
            </Line>
          ))}
        </Sheet>
      </Section>
      <Section title="Account">
        <Sheet>
          <Line first opens onPress={() => void openBrowserAsync(`${SERVER}/account`)}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.base }}>
              <Face name={me?.user.name ?? ""} size={40} picture={me?.picture} />
              <View style={{ flex: 1, gap: 2 }}>
                <Words strong>{me?.user.name}</Words>
                <Note>{me?.user.email}</Note>
              </View>
            </View>
            <Note>Your name, picture and ways to sign in are on the web</Note>
          </Line>
          <Line glyph="sign-out" glyphTone="danger" onPress={leave}>
            <Words tone="danger">Sign out</Words>
          </Line>
        </Sheet>
      </Section>
      <Note>Version {Constants.expoConfig?.version}</Note>
    </Screen>
  );
}
