import { useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { View } from "react-native";
import { span } from "../../../days.ts";
import { sayTime } from "../../../entries.tsx";
import { useHere } from "../../../here.ts";
import { SPACE } from "../../../look.ts";
import { PersonFace } from "../../../person-face.tsx";
import { sheetsQuery } from "../../../queries.ts";
import { Empty, Line, Note, Screen, Sheet, Waiting, Words } from "../../../ui.tsx";

export default function Approvals() {
  const org = useHere();
  const router = useRouter();
  const sheets = useQuery(sheetsQuery(org));
  return (
    <Screen onRefresh={() => sheets.refetch()}>
      {!sheets.data && (
        <Waiting
          what="what waits for you"
          error={sheets.error}
          onAgain={() => void sheets.refetch()}
        />
      )}
      {sheets.data?.length === 0 && (
        <Empty scene="approvals-none" title="Nothing waits for you">
          Weeks people submit on projects you lead or manage appear here.
        </Empty>
      )}
      {sheets.data && sheets.data.length > 0 && (
        <Sheet>
          {sheets.data.map((s, i) => (
            <Line
              key={s.id}
              first={i === 0}
              opens
              onPress={() => router.push(`/o/${org}/sheet/${s.id}` as "/")}
            >
              <View style={{ flexDirection: "row", alignItems: "center", gap: SPACE.base }}>
                <PersonFace id={s.user_id} name={s.person} />
                <View style={{ flex: 1, gap: SPACE.hair }}>
                  <Words strong>
                    {s.person}, {s.project?.name}
                  </Words>
                  <Note style={{ fontVariant: ["tabular-nums"] }}>
                    {span(s.week_on)}. {sayTime(s.seconds)}, {sayTime(s.billable_seconds)} billable
                  </Note>
                  {!s.may_decide && <Note>Someone else has to approve your own</Note>}
                </View>
              </View>
            </Line>
          ))}
        </Sheet>
      )}
    </Screen>
  );
}
