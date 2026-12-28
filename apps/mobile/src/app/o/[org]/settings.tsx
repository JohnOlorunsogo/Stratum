import { data, ifMatch, type PreferencesView } from "@stratum/api-client";
import { CLIENT_KINDS, NOTICE_KINDS } from "@stratum/shared/notice-words";
import { useQuery } from "@tanstack/react-query";
import { openBrowserAsync } from "expo-web-browser";
import { Switch, View } from "react-native";
import { useAction } from "../../../action.ts";
import { api, queries } from "../../../api.ts";
import { useHere } from "../../../here.ts";
import { SPACE, useColors } from "../../../look.ts";
import { PhoneAllows } from "../../../pushes-off.tsx";
import { preferencesQuery, useOrg } from "../../../queries.ts";
import { SERVER } from "../../../server.ts";
import {
  Button,
  Line,
  Note,
  Problem,
  Screen,
  Section,
  Sheet,
  Waiting,
  Words,
} from "../../../ui.tsx";

const WAYS = [
  ["app", "In the app"],
  ["email", "Email"],
  ["push", "Phone"],
] as const;

export default function Settings() {
  const colors = useColors();
  const org = useHere();
  const client = useOrg(org)?.role === "guest";
  const now = useQuery(preferencesQuery(org));
  const { busy, problem, run } = useAction();
  const { queryKey } = preferencesQuery(org);
  const save = (from: PreferencesView, kinds: PreferencesView["kinds"]) =>
    void run(async () => {
      try {
        const saved = await data(
          api.PATCH("/v1/orgs/{org_id}/notification-preferences", {
            params: { path: { org_id: org }, header: { "if-match": ifMatch(from.version) } },
            body: { kinds },
          }),
        );
        queries.setQueryData(queryKey, saved);
      } catch (e) {
        await queries.invalidateQueries({ queryKey });
        throw e;
      }
    });
  return (
    <Screen onRefresh={() => now.refetch()}>
      <PhoneAllows />
      <Problem>{problem}</Problem>
      {!now.data && (
        <Waiting what="your settings" error={now.error} onAgain={() => void now.refetch()} />
      )}
      {now.data && (
        <Section title="What you hear of">
          <Note>You are never told of what you did yourself.</Note>
          <Sheet>
            {(client ? CLIENT_KINDS : NOTICE_KINDS).map(({ id, text }, i) => {
              const ways = now.data.kinds[id];
              if (!ways) return null;
              return (
                <Line key={id} first={i === 0}>
                  <Words strong>{text}</Words>
                  <View
                    style={{
                      flexDirection: "row",
                      gap: SPACE.small,
                      paddingTop: SPACE.small,
                    }}
                  >
                    {WAYS.map(([way, name]) => (
                      <View
                        key={way}
                        style={{ flex: 1, gap: SPACE.hair, alignItems: "flex-start" }}
                      >
                        <Note>{name}</Note>
                        <View
                          style={{
                            borderRadius: 17,
                            borderWidth: 1,
                            borderColor: ways[way] ? "transparent" : colors.lineControl,
                          }}
                        >
                          <Switch
                            accessibilityLabel={`${name}: ${text}`}
                            value={ways[way]}
                            disabled={busy}
                            onValueChange={(on) =>
                              save(now.data, { ...now.data.kinds, [id]: { ...ways, [way]: on } })
                            }
                            trackColor={{ true: colors.accent, false: colors.well }}
                          />
                        </View>
                      </View>
                    ))}
                  </View>
                </Line>
              );
            })}
          </Sheet>
        </Section>
      )}
      <Button
        kind="quiet"
        onPress={() => void openBrowserAsync(`${SERVER}/o/${org}/notifications/settings`)}
      >
        Set quiet hours on the web
      </Button>
      <Button kind="quiet" onPress={() => void openBrowserAsync(`${SERVER}/account`)}>
        Your account on the web, to copy your data or delete it
      </Button>
    </Screen>
  );
}
