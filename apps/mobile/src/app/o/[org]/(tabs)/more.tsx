import { useQuery } from "@tanstack/react-query";
import Constants from "expo-constants";
import { useRouter } from "expo-router";
import { openBrowserAsync } from "expo-web-browser";
import { Alert } from "react-native";
import { signOut } from "../../../../api.ts";
import { useHere } from "../../../../here.ts";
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
          <Line first onPress={() => router.push(`/o/${org}/approvals` as "/")}>
            <Words>Approvals</Words>
            <Note>{waiting === 0 ? "Nothing waits for you" : `${waiting} waiting for you`}</Note>
          </Line>
        )}
        <Line first={!staff} onPress={() => router.push(`/o/${org}/settings` as "/")}>
          <Words>Notification settings</Words>
        </Line>
        <Line onPress={() => void openBrowserAsync(`${SERVER}/o/${org}`)}>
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
              <Words strong={o.id === org}>{o.name}</Words>
              {o.id === org && <Note>Open now</Note>}
            </Line>
          ))}
        </Sheet>
      </Section>
      <Section title="Account">
        <Sheet>
          <Line first>
            <Words>{me?.user.name}</Words>
            <Note>{me?.user.email}</Note>
          </Line>
          <Line onPress={leave}>
            <Words tone="redline">Sign out</Words>
          </Line>
        </Sheet>
      </Section>
      <Note>Version {Constants.expoConfig?.version}</Note>
    </Screen>
  );
}
